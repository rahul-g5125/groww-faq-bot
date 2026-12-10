"""Index SEBI safety and mutual-fund education guidance in Chroma.

The safety corpus is deliberately separate from scheme facts: it supplies
public protection guidance (passwords, phishing, fraud) without mixing it into
scheme-field retrieval.
"""
import argparse
import json
import os
import re
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from app.answers.retrieval import ROUTE
from app.ingest.catalogue import ROOT, read_registry
from app.ingest.chunks import digest
from app.ingest.disclosures import PRIVATE, clean, fetch
from app.ingest.index import LocalE5
from app.runtime import EMBEDDING_REVISION
from app.storage.db import connect, initialize

SKIP_LINES = {
    "home", "personal finance and investment", "securities market investment",
    "content", "topic of interest", "english", "हिंदी", "hindi",
}
SAFETY_HEADING = re.compile(r"password|fraud|phishing|otp|पासवर्ड|धोखाधड़ी", re.I)


def chunk_text(text, limit=700):
    """Split at sentence boundaries while keeping each Chroma document small."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    chunks, current = [], ""
    for sentence in sentences:
        candidate = (current + " " + sentence).strip()
        if current and len(candidate) > limit:
            chunks.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def extract_sections(body, source, checked):
    """Return self-contained safety passages with their page section."""
    soup = BeautifulSoup(body, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    root = soup.select_one(".page-content-wrapper") or soup

    title = clean(source.get("role", "SEBI guidance"))
    heading = title
    paragraphs = []
    sections = []
    headings = [clean(item.get_text(" ", strip=True))
                for item in root.find_all(["h1", "h2", "h3", "h4"])]
    headings = [item for item in headings if item]

    def flush():
        if paragraphs:
            sections.append((heading, " ".join(paragraphs)))
            paragraphs.clear()

    for element in root.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        text = clean(element.get_text(" ", strip=True))
        if not text:
            continue
        if element.name in ("h1", "h2", "h3", "h4"):
            flush()
            heading = text
            headings.append(text)
            continue
        if len(text) < 25 or text.lower() in SKIP_LINES or text in headings or text == title:
            continue
        # The SEBI pages repeat list text as a following paragraph.
        if not paragraphs or paragraphs[-1] != text:
            paragraphs.append(text)
    flush()

    records = []
    for section, text in sections:
        for index, chunk in enumerate(chunk_text(text), 1):
            records.append({
                "section": section,
                "text": chunk,
                "ordinal": index,
                "document": f"{title} | {section.rstrip(':')}: {chunk}",
            })

    # Headings such as “Do not share your Trading Password!” carry the advice
    # even when the page has no body paragraph beneath them.
    for text in dict.fromkeys(headings):
        if SAFETY_HEADING.search(text) and len(text) >= 10:
            records.append({
                "section": text,
                "text": text,
                "ordinal": 0,
                "document": f"{title} | Safety guidance: {text}",
            })

    videos = {}
    for link in root.select('a[href]'):
        href = link.get("href", "")
        if "youtube.com" not in href and "youtu.be" not in href:
            continue
        label = clean(link.get_text(" ", strip=True))
        language = label if label.lower() in ("english", "hindi", "हिंदी") else ""
        videos.setdefault(href, language)
    for href, language in videos.items():
        descriptor = f" in {language}" if language else ""
        records.append({
            "section": "Safety video",
            "text": f"SEBI safety video{descriptor}",
            "ordinal": 0,
            "document": f"{title} | Safety video{descriptor} — {href}",
            "video_url": href,
        })

    record_type = "safety" if "safety" in title.lower() else "education"
    for record in records:
        record["url"] = source["url"]
        record["checked_on"] = checked
        record["title"] = title
        record["source_role"] = source.get("role", "SEBI guidance")
        record["record_type"] = record_type
    return records


def read_all(chroma, path):
    total = chroma.get(path + "/count").raise_for_status().json()
    rows, offset = {}, 0
    while offset < total:
        batch = chroma.post(path + "/get", json={
            "include": ["documents", "metadatas"], "limit": 256, "offset": offset,
        }).raise_for_status().json()
        if not batch["ids"]:
            break
        rows.update(zip(batch["ids"], zip(batch["documents"], batch["metadatas"])))
        offset += len(batch["ids"])
    return rows


def refresh_safety(database, public, chroma):
    registry = read_registry()
    sources = [s for s in registry["sources"] if s.get("ingestion_use") == "education_only"]
    if not sources:
        return None, 0
    checked = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    rows = {}
    for source in sources:
        body = fetch(public, source["url"], {source["url"], *source.get("redirect_urls", [])})
        for record in extract_sections(body, source, checked):
            doc = " ".join(record["document"].split())
            if not doc or PRIVATE.search(doc):
                continue
            key = "safety-" + digest([record["url"], record["section"], record["text"]])[:24]
            if key in rows:
                key += "-" + digest([doc])[:8]
            metadata = {
                "record_type": record["record_type"],
                "url": record["url"],
                "title": record["title"],
                "section": record["section"],
                "source_role": record["source_role"],
                "language": "en",
                "checked_on": record["checked_on"],
            }
            if record.get("video_url"):
                metadata["video_url"] = record["video_url"]
            rows[key] = (doc, metadata)
    if not rows:
        raise ValueError("No eligible SEBI safety passages")

    fingerprint = digest([EMBEDDING_REVISION, rows])
    with closing(connect(database)) as db:
        current = db.execute("SELECT collection, fingerprint FROM safety_index WHERE singleton=1").fetchone()
        if current and current[1] == fingerprint and chroma.get(ROUTE + "/" + current[0]).is_success:
            return current[0], len(rows)
        encoder = LocalE5(Path(os.getenv("E5_MODEL_DIR", ROOT / ".runtime/e5" / EMBEDDING_REVISION)))
        entries = [(key, doc, meta, encoder.encode("passage: " + doc)) for key, (doc, meta) in rows.items()]
        name = "safety-guidance-" + uuid.uuid4().hex
        cid = chroma.post(ROUTE, json={"name": name}).raise_for_status().json()["id"]
        path = ROUTE + "/" + cid
        try:
            for start in range(0, len(entries), 64):
                batch = entries[start:start + 64]
                chroma.post(path + "/add", json={
                    "ids": [e[0] for e in batch],
                    "documents": [e[1] for e in batch],
                    "metadatas": [e[2] for e in batch],
                    "embeddings": [e[3] for e in batch],
                }).raise_for_status()
            actual = read_all(chroma, path)
            expected = {k: (doc, meta) for k, doc, meta, _ in entries}
            if actual != expected:
                raise ValueError("Safety collection readback failed")
            with db:
                db.execute("INSERT OR REPLACE INTO safety_index VALUES(1,?,?)", (name, fingerprint))
        except Exception:
            chroma.delete(ROUTE + "/" + cid)
            raise
    return name, len(rows)


if __name__ == "__main__":
    from app.ingest.refresh import writer
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path(os.getenv("SQLITE_PATH", ROOT / ".runtime/catalogue.db")))
    args = parser.parse_args()
    initialize(args.database, json.loads((ROOT / "reports/catalogue.json").read_text()))
    with writer(args.database), httpx.Client(timeout=30) as public, httpx.Client(
            base_url=os.getenv("CHROMA_URL", "http://127.0.0.1:18000"), timeout=30) as chroma:
        print(*refresh_safety(args.database, public, chroma))
