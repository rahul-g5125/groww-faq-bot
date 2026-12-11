import json
import os
import re

import httpx
from contextlib import asynccontextmanager, closing
from functools import lru_cache
from app.storage.releases import pin
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app.api.contracts import Ask, Reply
from app.answers.retrieval import retrieve, WORDS
from app.answers.generate import generate, grounded
from app.answers.groww import lookup as groww_lookup, indexed_record
from app.answers.safety import lookup as guidance_lookup
from app.ingest.chunks import digest
from app.ingest.catalogue import ROOT, read_registry
from app.storage.db import connect, count, initialize


def reviewed_reference(question, scheme, sources):
    """Offer an attributed publication or service guide when current evidence is unavailable."""
    for source in sources.values():
        ref = source.get("reviewed_reference")
        if not ref or ref["field"] != question.intent or source["status"] != "readable":
            continue
        if scheme and scheme["scope_name"] not in source["schemes"]:
            continue
        if question.intent == "statement":
            if question.document_type != ref["document_type"] or question.channel not in (None, "consolidated"):
                continue
        elif not scheme or (question.reporting_period and ref["period"][:7] != question.reporting_period):
            continue
        url = source["url"]
        if ref.get("page"):
            url += f"#page={ref['page']}"
        return "reference-" + digest([source["url"], ref]), ref, {"url": url, "role": source["role"], "checked_on": ref["reviewed_on"]}


def create_app(db_path=None, web_dir=None):
    from app.storage import bundle
    database = Path(db_path or os.getenv("SQLITE_PATH", ROOT / ".runtime/catalogue.db"))
    catalogue = json.loads((ROOT / "reports/catalogue.json").read_text())
    if bundle.enabled():
        database = bundle.database()
        catalogue = bundle.evidence()["catalogue"]
    schemes = {s["id"]: s for s in catalogue["schemes"]}
    registry = bundle.evidence()["registry"] if bundle.enabled() else read_registry()
    sources = {s["url"]: s for s in registry["sources"]}

    @asynccontextmanager
    async def lifespan(_app):
        initialize(database, catalogue)
        yield

    api = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    def invalid():
        count(database, "invalid")
        return JSONResponse({"error": "invalid_request"}, status_code=422)

    @api.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return invalid()

    @api.exception_handler(HTTPException)
    async def transport_error(request, exc):
        return JSONResponse({"error": "request_failed"}, status_code=exc.status_code)

    @api.middleware("http")
    async def privacy_headers(request: Request, call_next):
        if request.url.path == "/api/ask" and (request.url.query or
                request.headers.get("content-type", "").split(";")[0].lower() != "application/json"):
            response = invalid()
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    @lru_cache(maxsize=4)
    def snapshot(directory):
        if directory is None:
            return catalogue, schemes, registry, sources, database
        cat = json.loads((directory/"catalogue.json").read_text())
        reg = json.loads((directory/"sources.json").read_text())
        return cat, {s["id"]:s for s in cat["schemes"]}, reg, {s["url"]:s for s in reg["sources"]}, directory/"evidence.db"

    @api.get("/api/catalogue")
    def public_catalogue():
        _, schemes, registry, sources, _ = snapshot(pin(database))
        return [{"id": s["id"], "label": s["name"], "aliases": [s["scope_name"], *[a["name"] for a in s.get("aliases",[])]],
                 "plans": sorted({v["plan"] for v in s["variants"]}),
                 "reference": next(url for url in s["sources_by_use"]["disclosure_discovery"] if sources[url]["role"]=="AMC factsheet"),
                 "checked_on": sources[next(url for url in s["sources_by_use"]["disclosure_discovery"] if sources[url]["role"]=="AMC factsheet")].get("checked_on",registry["checked_on"])} for s in schemes.values()]

    @api.post("/api/ask", response_model=Reply, response_model_exclude_none=True)
    def ask(question: Ask):
        catalogue, schemes, registry, sources, evidence_db = snapshot(pin(database))
        scheme = schemes.get(question.scheme_id)
        if question.reporting_period and question.reporting_period > datetime.now(timezone.utc).strftime("%Y-%m"):
            return invalid()
        if scheme and (question.plan or question.option):
            option = "Cumulative" if question.scheme_id == "icici_nifty_50_index" and question.option == "Growth" else question.option
            if not any((not question.plan or v["plan"] == question.plan)
                       and (not option or v["option"] == option) for v in scheme["variants"]):
                return invalid()
        hi = question.language == "hi"
        choices = None
        as_of = None
        if question.intent in ("account_safety", "mutual_fund_education"):
            status = "insufficient_evidence"
            sentence = ("इस सुरक्षा सलाह की पुष्टि उपलब्ध स्रोत से नहीं हो सकी।" if hi
                        else "I could not verify this guidance from the available sources.")
            role = "SEBI account safety" if question.intent == "account_safety" else "SEBI education"
            source = next((s for s in sources.values() if s["role"] == role), None)
            if source is None:
                source = next(s for s in sources.values() if s["ingestion_use"] == "education_only")
            try:
                guidance = guidance_lookup(database, question)
            except (httpx.HTTPError, OSError, ImportError, RuntimeError):
                return JSONResponse({"error":"retrieval_unavailable"},status_code=503)
            if guidance:
                key, passage, approved, source, as_of = guidance
                answer = grounded(question, key, passage, approved)
                if answer:
                    sentence, status = answer, "evidence_found"
                else:
                    sentence = "Groq से उत्तर की पुष्टि नहीं हुई।" if hi else "Groq could not confirm an answer from the cited record."
        elif question.intent == "advice":
            status = "refusal"
            sentence = ("मैं इस फ़ंड की फ़ीस, जोखिम स्तर और लॉक-इन समझा सकता हूँ। खरीदने या बेचने का फैसला आपकी ओर से नहीं कर सकता।" if hi
                        else "I can help with fund facts such as fees and risk levels.")
            source = next(s for s in sources.values() if s["ingestion_use"] == "education_only")
        elif not scheme and question.intent != "statement":
            status = "clarification"
            sentence = "आप किस योजना के बारे में पूछ रहे हैं?" if hi else "Which scheme do you mean?"
            choices = [{"id":s["id"],"label":s["name"]} for s in schemes.values()]
            source = sources[catalogue["identity_source"]]
        else:
            status = "insufficient_evidence"
            topic = WORDS.get(question.intent, ("this fact","इस तथ्य"))[hi]
            sentence = (f"{topic} की पुष्टि उपलब्ध स्रोतों से नहीं हो सकी।" if hi
                        else f"I could not verify {topic} from the available disclosures.")
            if question.intent == "statement":
                if question.document_type == "realised_capital_gains" and question.channel == "consolidated":
                    source = next(s for s in sources.values() if s["ingestion_use"] == "consolidated_route_only")
                else:
                    source = next(s for s in sources.values() if s["ingestion_use"] == "education_only")
                if question.document_type is None:
                    status = "clarification"
                    sentence = ("आपको खाता, कैपिटल गेन या ईएलएसएस टैक्स स्टेटमेंट चाहिए?" if hi else
                                "Do you need an account statement, a realised capital-gains statement, or an ELSS tax statement?")
                elif question.channel == "groww":
                    sentence = ("इस स्टेटमेंट के लिए Groww की सत्यापित प्रक्रिया उपलब्ध नहीं है।" if hi else
                                "I could not verify the Groww steps for this statement.")
            else:
                source = next(s for s in sources.values() if s["role"] == "AMC factsheet"
                              and scheme["scope_name"] in s["schemes"])
                if question.channel == "groww":
                    source = next(s for s in sources.values() if s["role"] == "Groww listing"
                                  and scheme["scope_name"] in s["schemes"])
            if question.intent == "ter" and not question.plan and scheme and len({v["plan"] for v in scheme["variants"]}) > 1:
                status = "clarification"
                sentence = "डायरेक्ट प्लान या रेगुलर प्लान?" if hi else "Direct Plan or Regular Plan?"
            elif question.intent == "performance":
                status = "refusal"
                sentence = "प्रदर्शन के लिए योजना की आधिकारिक फ़ैक्टशीट देखें।" if hi else "See the scheme’s official factsheet for performance."
            else:
                try:
                    listing = groww_lookup(database, question, scheme, sources)
                    evidence = None if listing or question.channel == "groww" else retrieve(evidence_db, question, scheme)
                except (httpx.HTTPError, OSError, ImportError, RuntimeError):
                    return JSONResponse({"error":"retrieval_unavailable"},status_code=503)
                if listing:
                    key, passage, approved, source, as_of = listing
                    answer = grounded(question, key, passage, approved)
                    if answer:
                        sentence, status = answer, "evidence_found"
                    else:
                        sentence = "Groq से उत्तर की पुष्टि नहीं हुई।" if hi else "Groq could not confirm an answer from the cited record."
                elif evidence:
                    meta, blocks = evidence
                    anchor = f"#page={meta['page']}" if meta.get("page") else ""
                    source = {"url":meta["url"]+anchor, "role":sources[meta["url"]]["role"]+" · "+blocks[0]["locator"],
                              "checked_on":meta["checked_on"]}
                    as_of = meta.get("reporting_period") or meta.get("effective_on")
                    validated = generate(question, (scheme or {}).get("name",""), meta, blocks)
                    if validated:
                        status = "fact"
                        sentence = validated
                elif status == "insufficient_evidence" and (question.channel != "groww" or question.intent == "statement"):
                    reference = reviewed_reference(question, scheme, sources)
                    if reference:
                        key, ref, source = reference
                        try:
                            hit = indexed_record(database, key)
                        except httpx.HTTPError:
                            return JSONResponse({"error":"retrieval_unavailable"}, status_code=503)
                        if hit and hit["documents"][0] == ref["en"] + "\n" + ref["hi"]:
                            answer = grounded(question, key, hit["documents"][0], ref[question.language])
                            if answer:
                                sentence, status = answer, "evidence_found"
                                as_of = ref.get("period")
        if status in ("fact", "evidence_found"):
            with closing(connect(database)) as db, db:
                db.execute("INSERT INTO retrieval_count VALUES(1,1) ON CONFLICT(singleton) DO UPDATE SET total=total+1")
        else:
            count(database, status)
        return Reply(status=status, language=question.language, sentences=[sentence] if status == "evidence_found" else re.split(r"(?<=[।.!?])\s+", sentence), choices=choices,
                     source={"title": source["role"], "url": source["url"]},
                     source_date={"as_of":as_of,"last_verified_on": date.fromisoformat(source.get("checked_on", registry["checked_on"]))})

    assets = Path(web_dir or ROOT / "web/dist")
    if assets.is_dir():
        api.mount("/", StaticFiles(directory=assets, html=True), name="web")
    return api


app = create_app()
