"""Look up one scheme/field record in the published Groww collection."""
import os
from contextlib import closing
import httpx
from app.answers.retrieval import ROUTE
from app.ingest.groww import FACT_RECORDS, LABELS
from app.storage.db import connect


def lookup(database, question, scheme, sources):
    if question.intent == "groww_fact":
        return _supplemental(database, question, scheme, sources)
    if (not scheme or question.intent not in LABELS or question.channel == "amc"
            or question.plan == "Regular Plan" or question.option not in (None,"Growth","Cumulative")
            or question.frequency):
        return None
    key = f"{scheme['id']}-{question.intent}"
    hits = indexed_record(database, key)
    if not hits:
        return None
    meta = hits["metadatas"][0]
    source = sources.get(meta["url"])
    if (not source or source["role"] != "Groww listing" or scheme["scope_name"] not in source["schemes"]
            or meta["scheme"] != scheme["id"] or meta["field"] != question.intent
            or question.reporting_period and meta["reporting_date"][:7] != question.reporting_period):
        return None
    hi = question.language == "hi"
    label = LABELS[question.intent][hi]
    date = meta["reporting_date"] or meta["checked_on"]
    when = ("प्रकाशित तारीख" if hi else "as of") if meta["reporting_date"] else ("पेज देखा गया" if hi else "page checked")
    sentence = f"Groww · {scheme['scope_name']} · Direct Growth — {label}: {meta['value']} ({when} {date})."
    passage = f"{hits['documents'][0]} ({when} {date}). Source: {source['url']}"
    return key, passage, sentence, dict(role="Groww · "+scheme["scope_name"],url=source["url"],checked_on=meta["checked_on"]), meta["reporting_date"] or None


def _supplemental(database, question, scheme, sources):
    """Return a bounded supplemental fact such as rating, sector mix or a FAQ."""
    record = FACT_RECORDS.get(question.fact_topic)
    if (not scheme or not record or question.channel == "amc" or question.plan == "Regular Plan"
            or question.option not in (None,"Growth","Cumulative") or question.frequency):
        return None
    suffix, field, label_en, label_hi = record
    key = f"{scheme['id']}-{suffix}"
    hits = indexed_record(database, key)
    if not hits:
        return None
    meta = hits["metadatas"][0]
    source = sources.get(meta["url"])
    if (not source or source["role"] != "Groww listing" or scheme["scope_name"] not in source["schemes"]
            or meta.get("scheme") != scheme["id"] or meta.get("field") != field
            or not meta.get("value")
            or question.reporting_period and meta.get("reporting_date","")[:7] != question.reporting_period):
        return None
    hi = question.language == "hi"
    label = label_hi if hi else label_en
    period = meta.get("reporting_date")
    date = period or meta["checked_on"]
    when = ("प्रकाशित तारीख" if hi else "as of") if period else ("पेज देखा गया" if hi else "page checked")
    sentence = f"Groww · {scheme['scope_name']} · Direct Growth — {label}: {meta['value']} ({when} {date})."
    passage = f"{hits['documents'][0]} ({when} {date}). Source: {source['url']}"
    return (key, passage, sentence,
            dict(role="Groww · "+scheme["scope_name"], url=source["url"], checked_on=meta["checked_on"]),
            period or None)


def indexed_record(database, key):
    from app.storage import bundle
    if bundle.enabled():
        return bundle.record(key)
    with closing(connect(database)) as db:
        active = db.execute("SELECT collection FROM groww_index WHERE singleton=1").fetchone()
    if not active:
        return None
    with httpx.Client(base_url=os.getenv("CHROMA_URL","http://127.0.0.1:18000"),timeout=5) as http:
        cid = http.get(ROUTE+"/"+active[0]).raise_for_status().json()["id"]
        hits = http.post(ROUTE+"/"+cid+"/get",json={"ids":[key],"include":["metadatas","documents"]}).raise_for_status().json()
    if hits["ids"] != [key]:
        return None
    return hits
