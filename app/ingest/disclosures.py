"""Fetch registered disclosures and stage attributable source spans for field review."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
from contextlib import closing
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from zipfile import BadZipFile

from app.ingest.catalogue import ROOT, read_registry, save
from app.storage.db import connect, initialize

LIMIT = 40 * 1024 * 1024
CAMS = "https://www.camsonline.com/InvestorServices/COL_ISGainStmt.aspx"
PRIVATE = re.compile(r"[\w.+-]+@[\w.-]+|\b[A-Z]{5}\d{4}[A-Z]\b|\b(?:\d[ -]?){10,12}\b|\b(?:illustration|for example|folio number|annualised returns?|CAGR)\b", re.I)


def fetch(client, url, allowed):
    for _ in range(6):
        if url not in allowed or urlsplit(url).scheme != "https":
            raise ValueError("Destination outside registered HTTPS URLs")
        with client.stream("GET", url, follow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            data = bytearray()
            for part in response.iter_bytes():
                data.extend(part)
                if len(data) > LIMIT:
                    raise ValueError("Disclosure exceeds size limit")
            return bytes(data)
    raise ValueError("Redirect limit reached")


def clean(text):
    return " ".join(text.split())


def extract(body, rule):
    """Restrict matching to a reviewed page, DOM element or structured row."""
    kind = rule["format"]
    if kind == "pdf":
        reader = PdfReader(io.BytesIO(body))
        section = clean(reader.pages[rule["page"] - 1].extract_text())
    elif kind == "html":
        soup = BeautifulSoup(body, "html.parser")
        matches = []
        for node in soup.select(rule["selector"]):
            if rule.get("destination") and not any(
                urljoin(rule["url"], a.get("href", "")) == rule["destination"] for a in node.select("a[href]")
            ):
                continue
            matches.append(clean(node.get_text(" ", strip=True)))
        section = "\n".join(matches)
    elif kind in ("csv", "xlsx"):
        if kind == "xlsx":
            with closing(load_workbook(io.BytesIO(body), read_only=True, data_only=True)) as workbook:
                rows = list(workbook[rule["sheet"]].values)
        else:
            rows = list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))
        headers = list(rows[0])
        if headers != rule["headers"]:
            raise ValueError("Structured disclosure headers changed")
        selected = [row for row in rows[1:] if all(str(row[headers.index(k)]) == v for k,v in rule["match"].items())]
        if len(selected) != 1:
            raise ValueError("Expected one matching variant row")
        section = " | ".join(f"{k}: {v}" for k,v in zip(headers, selected[0]))
    else:
        raise ValueError("Unsupported disclosure format")
    if any(clean(anchor).lower() not in section.lower() for anchor in rule.get("anchors", [])):
        raise ValueError("Scope or date anchor missing")
    matches = list(re.finditer(rule["pattern"], section, re.I))
    if len(matches) != 1:
        raise ValueError("Expected one attributable source span")
    text = clean(matches[0].group())
    for note in rule.get("notes", []):
        found = list(re.finditer(note, section, re.I))
        if len(found) != 1:
            raise ValueError("Required disclosure footnote missing or ambiguous")
        text += " " + clean(found[0].group())
    if len(text) > 4000 or PRIVATE.search(text):
        raise ValueError("Span excluded by eligibility filter")
    return text


def monthly_period_is_recent(period, day):
    prior_month = (date.fromisoformat(day).replace(day=1) - timedelta(days=1)).isoformat()[:7]
    return bool(period and prior_month <= period[:7] <= day[:7])


def select(blocks, field, scheme, variant, day, plan=None):
    """Resolve current evidence. A review window attests calendar/addendum checks."""
    candidates = []
    superseded = set()
    for b in blocks:
        if (b["field"], b["scheme"]) != (field, scheme):
            continue
        if b.get("variant"):
            applicable = b["variant"] == variant
        elif b.get("plan"):
            applicable = b["plan"] == plan
        else:
            applicable = b.get("scheme_wide", False)
        if not applicable:
            continue
        if field == "ter" and (not (b.get("plan") or b.get("variant")) or b.get("measure") != "total"):
            continue
        if b.get("effective_on", "") > day or b.get("reporting_period", "") > day:
            continue
        if b.get("supersedes") and b.get("effective_on"):
            superseded.update(b["supersedes"])
        if not b.get("verified_through") or b["verified_through"] < day:
            continue
        if field in ("ter", "scheme_riskometer") and not monthly_period_is_recent(b.get("reporting_period"), day):
            continue
        candidates.append(b)
    candidates = [b for b in candidates if b["id"] not in superseded]
    if not candidates:
        return None
    def rank(b):
        return b["authority"], b.get("effective_on", ""), b.get("reporting_period", "")
    best = max(map(rank, candidates))
    tied = [b for b in candidates if rank(b) == best]
    return tied[0] if len({(b["text"], b.get("status")) for b in tied}) == 1 else None


def run(database, report, client, *, catalogue=None, previous=None, rule_hashes=None):
    registry = read_registry()
    catalogue = catalogue or json.loads((ROOT / "reports/catalogue.json").read_text())
    rules = json.loads((ROOT / "data/disclosure-rules.json").read_text())
    sources = {s["url"]: s for s in registry["sources"]}
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    blocks, gaps = [], []
    for url in dict.fromkeys(rule["url"] for rule in rules):
        source = sources[url]
        if source["ingestion_use"] not in {"scheme_evidence_candidate","education_only","consolidated_route_only","require_textual_evidence"}:
            raise ValueError("Source role cannot supply evidence")
        try:
            body = fetch(client, url, {url, *source.get("redirect_urls", [])})
        except (ValueError, httpx.HTTPError) as exc:
            reason = f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
            gaps.append({"url":url,"reason":reason})
            continue
        version_hash = hashlib.sha256(body).hexdigest()
        for rule in (r for r in rules if r["url"] == url):
            if rule.get("scheme") and rule["scheme"] not in {registry["identities"][n]["id"] for n in source["schemes"]}:
                raise ValueError("Scheme outside registered scope")
            try:
                prior = (previous or {}).get(rule["id"])
                rule_hash = hashlib.sha256(json.dumps(rule,sort_keys=True).encode()).hexdigest()
                reusable = (prior and prior["url"] == url and prior["version"] == version_hash
                            and (rule_hashes or {}).get(rule["id"]) == rule_hash)
                text = prior["text"] if reusable else extract(body, rule)
                if rule.get("destination"):
                    if rule["destination"] != CAMS:
                        raise ValueError("Unknown consolidated route")
                    fetch(client, CAMS, {CAMS})
            except (ValueError, KeyError, IndexError, PdfReadError, BadZipFile, httpx.HTTPError) as exc:
                gaps.append({"url":url,"field":rule["field"],"reason":str(exc)[:180]})
                continue
            block = {k:v for k,v in rule.items() if k not in {"pattern","selector","anchors","match"}}
            block.update(text=text, version=version_hash, checked_on=today)
            # A changed document needs a new review before asserting currency.
            if block.get("reviewed_hash") != block["version"]:
                block.pop("verified_through", None)
            blocks.append(block)
    initialize(database,catalogue)
    with closing(connect(database)) as db, db:
        for b in blocks:
            db.execute("""INSERT INTO source_version(url,content_hash,published_on,effective_on,reporting_period,last_verified_on)
                VALUES(?,?,?,?,?,?) ON CONFLICT(url,content_hash) DO UPDATE SET last_verified_on=excluded.last_verified_on""",
                (b["url"], b["version"], b.get("published_on"), b.get("effective_on"), b.get("reporting_period"), today))
            version = db.execute("SELECT id FROM source_version WHERE url=? AND content_hash=?", (b["url"],b["version"])).fetchone()[0]
            db.execute("INSERT OR REPLACE INTO evidence_block VALUES(?,?,?,?,?)",
                       (version,b["id"],b.get("scheme"),b["locator"],b["text"]))
            db.execute("INSERT OR REPLACE INTO disclosure_metadata VALUES(?,?,?)",
                       (version,b["id"],json.dumps({k:v for k,v in b.items() if k != "text"})))
    matrix = {}
    for s in catalogue["schemes"]:
        matrix[s["id"]] = {}
        for v in s["variants"]:
            fields = {}
            for field, gap in s["current_fields"].items():
                hit = select(blocks, field, s["id"], v["amfi_code"], today, v["plan"])
                fields[field] = {"status": hit.get("status", "verified"), "block":hit["id"], "version":hit["version"]} if hit else gap
            matrix[s["id"]][v["amfi_code"]] = fields
    save(report,json.dumps(dict(checked_on=today,blocks=blocks,gaps=gaps,verification_gaps=registry["verification_gaps"],fields=matrix),indent=2,ensure_ascii=False)+"\n")
    return len(blocks), len(gaps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(os.environ.get("SQLITE_PATH", ROOT/".runtime/catalogue.db")))
    parser.add_argument("--report", type=Path, default=ROOT/"reports/disclosures.json")
    args = parser.parse_args()
    with httpx.Client(timeout=30) as client:
        blocks, gaps = run(args.database,args.report,client)
    print(f"Staged {blocks} evidence blocks. Recorded {gaps} extraction gaps.")
