"""Select a single attributable disclosure from the active local index."""
import json
import os
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from app.ingest.catalogue import ROOT
from app.ingest.chunks import recover_parent
from app.ingest.index import LocalE5
from app.ingest.disclosures import monthly_period_is_recent
from app.runtime import EMBEDDING_MODEL, EMBEDDING_REVISION
from app.storage.db import connect

ROUTE = "/api/v2/tenants/default_tenant/databases/default_database/collections"
WORDS = {
    "ter": ("total expense ratio", "कुल व्यय अनुपात"),
    "exit_load": ("exit load redemption schedule", "एग्जिट लोड की शर्तें"),
    "minimum_sip": ("minimum SIP instalment", "न्यूनतम एसआईपी राशि"),
    "primary_benchmark": ("primary benchmark", "मुख्य बेंचमार्क"),
    "scheme_riskometer": ("scheme Riskometer risk level", "योजना का जोखिम स्तर"),
    "elss_lock_in": ("ELSS lock-in period", "लॉक-इन अवधि"),
    "statement": ("statement instructions", "स्टेटमेंट प्राप्त करने की प्रक्रिया"),
}


@lru_cache(maxsize=1)
def encoder():
    return LocalE5(Path(os.getenv("E5_MODEL_DIR", ROOT / ".runtime/e5" / EMBEDDING_REVISION)))


def canonical(q, name):
    parts = [name, WORDS[q.intent][q.language == "hi"], q.plan, q.option, q.frequency,
             q.document_type, q.channel, q.reporting_period]
    return " ".join(x for x in parts if x)


def applicable(meta, q, today, variants):
    if meta["field"] != q.intent:
        return False
    if q.intent == "statement":
        if not q.document_type or not q.channel:
            return False
        if q.channel == "consolidated":
            if (q.document_type, meta.get("provider"), meta.get("document_type")) != (
                    "realised_capital_gains","CAMS","consolidated_realised_gains"):
                return False
        elif (meta.get("channel"),meta.get("document_type")) != (q.channel,q.document_type):
            return False
    elif meta.get("scheme") != q.scheme_id:
        return False
    if q.intent == "ter" and (not q.plan or meta.get("measure") != "total"):
        return False
    if meta.get("variant"):
        if meta["variant"] not in variants:
            return False
    elif meta.get("plan"):
        if meta["plan"] != q.plan:
            return False
    elif q.intent != "statement" and (not meta.get("scheme_wide") or q.intent == "ter"):
        return False
    for key in ("option","frequency","channel"):
        asked = getattr(q,key)
        stated = meta.get(key)
        if key == "channel" and q.intent == "statement":
            continue
        if stated != asked and (stated or (asked and key in ("frequency","channel"))):
            return False
    period = meta.get("reporting_period","")
    effective = meta.get("effective_on","")
    if q.reporting_period:
        return period[:7] == q.reporting_period and effective[:7] <= q.reporting_period
    if q.intent in ("ter","scheme_riskometer") and not monthly_period_is_recent(period,today):
        return False
    return meta.get("verified_through","") >= today and effective <= today and period <= today


def retrieve(db_path, q, scheme, model=None, client=None):
    if q.intent not in WORDS:
        return None
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    variants = {v["amfi_code"] for v in (scheme or {}).get("variants",[])
                if q.plan == v["plan"] and q.option == v["option"]}
    with closing(connect(db_path)) as db:
        release = db.execute("""SELECT collection FROM active_index a JOIN index_release r ON r.id=a.release_id
            WHERE r.embedding_revision=? AND r.embedding_model=?""",(EMBEDDING_REVISION,EMBEDDING_MODEL)).fetchone()
        if not release:
            return None
        collection = release[0]
        rows = db.execute("""SELECT DISTINCT c.parent_id, m.metadata_json FROM index_chunk c
            JOIN chunk_parent_block p USING(parent_id) JOIN disclosure_metadata m USING(version_id,block_id)
            WHERE c.collection=? AND p.ordinal=0 AND json_extract(m.metadata_json,'$.field')=?""",(collection,q.intent))
        candidates = {}
        superseded = set()
        for parent, data in rows:
            meta = json.loads(data)
            if applicable(meta,q,today,variants):
                candidates[parent] = meta
            if meta.get("supersedes") and meta.get("effective_on","9999") <= (q.reporting_period+"-01" if q.reporting_period else today):
                if meta.get("scheme")==q.scheme_id and meta.get("plan") in (None,q.plan):
                    superseded.update(meta["supersedes"])
        candidates = {p:m for p,m in candidates.items() if m["id"] not in superseded}
        if not candidates:
            return None
        def priority(m):
            return (m["authority"],m.get("effective_on",""),m.get("reporting_period",""))
        highest = max(map(priority,candidates.values()))
        candidates = {p:m for p,m in candidates.items() if priority(m)==highest}
        parents = {p:recover_parent(db,p) for p in candidates}
        if len({tuple(row["text"] for row in block) for block in parents.values()}) != 1:
            return None
        from app.storage import bundle
        if bundle.enabled():
            # The bounded intent plus scheme/variant/period filters above select
            # a unique highest-authority passage. No semantic search is claimed
            # in snapshot mode; the unchanged answer validator still applies.
            parent = sorted(candidates)[0]
            return candidates[parent], parents[parent]
        vector = (model or encoder()).query(canonical(q,(scheme or {}).get("name","")))
        def query(http):
            cid = http.get(ROUTE+"/"+collection).raise_for_status().json()["id"]
            return http.post(ROUTE+"/"+cid+"/query",json={"query_embeddings":[vector],
                "where":{"parent_id":{"$in":list(candidates)}},"n_results":min(5,len(candidates)),
                "include":["metadatas","distances"]}).raise_for_status().json()
        if client is None:
            with httpx.Client(base_url=os.getenv("CHROMA_URL","http://127.0.0.1:18000"),timeout=10) as http:
                hits = query(http)
        else:
            hits = query(client)
        for m,d in zip(hits["metadatas"][0],hits["distances"][0]):
            p = m["parent_id"]
            if p in candidates and 0 <= d <= MAX_DISTANCE:
                return candidates[p], parents[p]
    return None


# Squared L2 distance on normalised E5 embeddings.
MAX_DISTANCE = json.loads(Path(__file__).with_name("calibration.json").read_text())["threshold"]
