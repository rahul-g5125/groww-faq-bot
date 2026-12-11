"""Export active public evidence for a Vercel deployment; run from project root."""
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.answers.retrieval import ROUTE
from app.answers.safety import lookup, QUERIES
from app.api.contracts import Ask
from app.ingest.catalogue import ROOT, read_registry
from app.storage.releases import pin


def export(database, output):
    release = pin(database)
    evidence_db = release / "evidence.db" if release else database
    catalogue = json.loads((release / "catalogue.json" if release else ROOT / "reports/catalogue.json").read_text())
    registry = json.loads((release / "sources.json").read_text()) if release else read_registry()
    with closing(sqlite3.connect(database)) as active:
        collection = active.execute("SELECT collection FROM groww_index WHERE singleton=1").fetchone()
    if not collection:
        raise ValueError("Publish the Groww collection before exporting")
    rows = {}
    with httpx.Client(base_url=os.getenv("CHROMA_URL", "http://127.0.0.1:18000"), timeout=30) as http:
        cid = http.get(ROUTE + "/" + collection[0]).raise_for_status().json()["id"]
        total = http.get(ROUTE + "/" + cid + "/count").raise_for_status().json()
        for offset in range(0, total, 256):
            batch = http.post(ROUTE + "/" + cid + "/get", json={
                "offset": offset, "limit": 256, "include": ["documents", "metadatas"],
            }).raise_for_status().json()
            for key, document, metadata in zip(batch["ids"], batch["documents"], batch["metadatas"]):
                rows[key] = {"document": document, "metadata": metadata}
        if len(rows) != total:
            raise ValueError("Incomplete collection export")
    guidance = {}
    for intent in QUERIES:
        selected = lookup(database, Ask(language="en", intent=intent))
        if not selected:
            raise ValueError(f"Missing guidance: {intent}")
        key, passage, _, source, checked = selected
        guidance[intent] = {"id": key, "passage": passage, "source": source, "checked_on": checked}
    # Copy the serving evidence, not historical releases or per-user counters.
    with closing(sqlite3.connect(evidence_db)) as source, closing(sqlite3.connect(":memory:")) as target:
        source.backup(target)
        for table in ("published_snapshot", "service_count", "retrieval_count"):
            if target.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                target.execute(f"DELETE FROM {table}")
        target.commit()
        sql = "\n".join(target.iterdump())
    data = {"version": 1, "exported_on": datetime.now(timezone.utc).isoformat(),
            "catalogue": catalogue, "registry": registry, "database_sql": sql,
            "groww_collection": collection[0], "groww": rows, "guidance": guidance}
    # Publish only a complete export.
    temporary = output.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(output)
    print(f"Exported {len(rows)} Groww records and {len(guidance)} guidance records to {output}")


if __name__ == "__main__":
    export(Path(os.getenv("SQLITE_PATH", ROOT / ".runtime/catalogue.db")),
           ROOT / "data/serverless-evidence.json")
