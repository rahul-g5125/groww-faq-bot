"""Build scoped passages exclusively from the current disclosure run."""
import hashlib
import json
import re
from collections import defaultdict

from app.ingest.disclosures import PRIVATE

FINANCIAL_USES = {"scheme_evidence_candidate", "require_textual_evidence"}
SCOPE = ("url", "version", "scheme", "field", "plan", "option", "variant", "effective_on",
         "reporting_period", "published_on", "verified_through", "provider", "document_type",
         "channel", "frequency", "measure", "language", "scheme_wide", "authority")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def eligible_sections(db, registry, report):
    sources = {s["url"]: s for s in registry["sources"]}
    groups = defaultdict(list)
    seen = set()
    for b in report["blocks"]:
        source = sources.get(b["url"])
        if not source:
            continue
        use = source["ingestion_use"]
        if use in FINANCIAL_USES:
            if b["scheme"] not in {registry["identities"][n]["id"] for n in source["schemes"]}:
                continue
        elif use == "education_only":
            if b["field"] != "education" or b["scheme"] is not None:
                continue
        elif use == "consolidated_route_only":
            if (b.get("provider"), b.get("document_type"), b["field"], b["scheme"]) != (
                    "CAMS", "consolidated_realised_gains", "statement", None):
                continue
        else:
            continue
        if not b["text"].strip() or PRIVATE.search(b["text"]):
            continue
        row = db.execute("""SELECT e.eligible_text, m.metadata_json FROM evidence_block e
            JOIN source_version v ON e.version_id=v.id
            JOIN disclosure_metadata m USING(version_id,block_id)
            WHERE v.url=? AND v.content_hash=? AND e.block_id=?""",
            (b["url"], b["version"], b["id"])).fetchone()
        if not row or row[0] != b["text"] or json.loads(row[1]) != {k:v for k,v in b.items() if k!="text"}:
            raise ValueError("Disclosure report and SQLite evidence disagree. Rerun disclosure loading.")
        key = (b["url"], b["version"], b["id"])
        if key in seen:
            raise ValueError("Duplicate block in disclosure run")
        seen.add(key)
        # A reviewed continuation may span pages, while preserving each original locator.
        section = b.get("section_id", b["locator"])
        groups[tuple(b.get(k) for k in SCOPE) + (section,)].append(b)
    return list(groups.values())


def boundaries(blocks, propose):
    ids = [b["id"] for b in blocks]
    for _ in range(2):
        try:
            groups = propose(blocks)
            if (isinstance(groups, list) and all(isinstance(g, list) and g for g in groups)
                    and [i for group in groups for i in group] == ids):
                return groups, False
        except (ValueError, KeyError, TypeError):
            pass
    return [[i] for i in ids], True


def passage_parts(blocks, count):
    """Keep each complete evidence unit intact. Repeat its governing context on splits."""
    first = blocks[0]
    heading = " | ".join(str(first[k]) for k in ("scheme", "provider", "field", "plan", "option",
                      "reporting_period", "effective_on") if first.get(k))
    def render(body):
        return "passage: " + heading + "\n" + "\n".join(body)

    rows = []
    for b in blocks:
        text = b["text"]
        if b["field"] == "ter" and b.get("plan") == "Direct Plan" and "Other :" in text:
            columns = re.fullmatch(r"(Total Expense Ratio @@ :) Other : [\d.]+% p\. a\. (Direct : [\d.]+% p\. a\. @@ .+)", text)
            if not columns:
                raise ValueError("Unresolved TER column boundaries")
            text = " ".join(columns.groups())
        context = b.get("context", [])
        def unit(text):
            return "\n".join([*context, text])
        if count(render([unit(text)])) <= 512:
            rows.append(unit(text))
        elif b["field"] == "exit_load" and "•" in text and not b.get("notes"):
            header, *tiers = text.split("•")
            for tier in tiers:
                rows.append(unit(header.strip() + " • " + tier.strip()))
        else:
            raise ValueError("Oversized indivisible evidence unit")
    parts, current = [], []
    for row in rows:
        if count(render([row])) > 512:
            raise ValueError("Oversized row with required context")
        if current and count(render(current + [row])) > 512:
            parts.append(render(current))
            current = []
        current.append(row)
    return parts + [render(current)]


def recover_parent(db, parent_id):
    rows = db.execute("""SELECT e.eligible_text, e.section_or_page, e.block_id, v.url, v.content_hash
        FROM chunk_parent_block p JOIN evidence_block e USING(version_id,block_id)
        JOIN source_version v ON v.id=e.version_id
        WHERE p.parent_id=? ORDER BY p.ordinal""", (parent_id,))
    return [dict(zip(("text","locator","id","url","version"),row)) for row in rows]
