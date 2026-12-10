"""Activate a locally staged collection after verifying its chunk membership."""
import json
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.answers.retrieval import ROUTE
from app.ingest.catalogue import ROOT
from app.runtime import EMBEDDING_MODEL, EMBEDDING_REVISION
from app.storage.db import connect


def activate(db, http, manifest):
    name = manifest["collection"]
    if (manifest["model"], manifest["revision"]) != (EMBEDDING_MODEL, EMBEDDING_REVISION):
        raise ValueError("Incompatible embedding revision")
    cid = http.get(ROUTE+"/"+name).raise_for_status().json()["id"]
    found = http.post(ROUTE+"/"+cid+"/get",json={"include":[]}).raise_for_status().json()["ids"]
    expected = {r[0] for r in db.execute("SELECT chunk_id FROM index_chunk WHERE collection=?",(name,))}
    if not expected or set(found)!=expected or len(expected)!=manifest["passages"]:
        raise ValueError("Staged index and local SQLite differ")
    now = datetime.now(timezone.utc).isoformat()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id FROM index_release WHERE collection=?",(name,)).fetchone()
        if row:
            release = row[0]
        else:
            release = db.execute("INSERT INTO refresh_run(started_at,finished_at,status) VALUES(?,?,'healthy')",(now,now)).lastrowid
            db.execute("INSERT INTO index_release VALUES(?,?,?,?)",(release,name,EMBEDDING_MODEL,EMBEDDING_REVISION))
        db.execute("INSERT OR REPLACE INTO active_index VALUES(1,?)",(release,))


if __name__=="__main__":
    manifest=json.loads(Path(os.getenv("INDEX_MANIFEST",ROOT/"reports/index.json")).read_text())
    with closing(connect(Path(os.getenv("SQLITE_PATH",ROOT/".runtime/catalogue.db")))) as db, httpx.Client(
            base_url=os.getenv("CHROMA_URL","http://127.0.0.1:18000")) as http:
        activate(db,http,manifest)
    print("Active collection",manifest["collection"])
