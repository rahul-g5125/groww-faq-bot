"""Select reviewed SEBI safety or education guidance from the active collection."""
import os
from contextlib import closing

import httpx

from app.answers.retrieval import ROUTE, encoder
from app.storage.db import connect

QUERIES = {
    "account_safety": (
        "SEBI account safety: never share your trading password; fraud and "
        "unauthorised transactions"
    ),
    "mutual_fund_education": (
        "SEBI mutual fund basics: what is a mutual fund and how an asset "
        "management company invests pooled money"
    ),
}

APPROVED = {
    "account_safety": {
        "en": "SEBI advises never to share your trading password; sharing account credentials can lead to fraud and unauthorised transactions.",
        "hi": "SEBI की सलाह है कि अपना ट्रेडिंग पासवर्ड किसी के साथ साझा न करें; खाते की जानकारी साझा करने से धोखाधड़ी और अनधिकृत लेनदेन का जोखिम होता है।",
    },
    "mutual_fund_education": {
        "en": "A mutual fund pools money from many investors, and a professional asset management company invests it in securities according to the scheme's stated objective.",
        "hi": "म्यूचुअल फंड कई निवेशकों का पैसा जमा करता है, और एक पेशेवर परिसंपत्ति प्रबंधन कंपनी योजना के घोषित उद्देश्य के अनुसार उसका निवेश करती है।",
    },
}


def lookup(database, question, client=None):
    """Return one guidance record, its approved wording and its public source."""
    if question.intent not in QUERIES:
        return None
    from app.storage import bundle
    if bundle.enabled():
        row = bundle.evidence()["guidance"].get(question.intent)
        if row is None:
            return None
        return (row["id"], row["passage"], APPROVED[question.intent][question.language],
                row["source"], row["checked_on"])
    with closing(connect(database)) as db:
        active = db.execute("SELECT collection FROM safety_index WHERE singleton=1").fetchone()
    if not active:
        return None

    collection = active[0]
    record_type = "safety" if question.intent == "account_safety" else "education"
    vector = encoder().query(QUERIES[question.intent])

    def query(http):
        cid = http.get(ROUTE + "/" + collection).raise_for_status().json()["id"]
        return http.post(ROUTE + "/" + cid + "/query", json={
            "query_embeddings": [vector],
            "where": {"record_type": record_type},
            "n_results": 10,
            "include": ["documents", "metadatas"],
        }).raise_for_status().json()

    if client is None:
        with httpx.Client(base_url=os.getenv("CHROMA_URL", "http://127.0.0.1:18000"),
                          timeout=10) as http:
            hits = query(http)
    else:
        hits = query(client)
    if not hits.get("ids") or not hits["ids"][0]:
        return None

    candidates = list(zip(hits["ids"][0], hits["documents"][0], hits["metadatas"][0]))
    # Prefer a substantive passage over a heading-only or video-link record.
    key, passage, meta = next(
        (item for item in candidates if len(item[1]) >= 120), candidates[0])
    source = {
        "role": meta.get("source_role", "SEBI guidance"),
        "url": meta["url"],
        "checked_on": meta["checked_on"],
    }
    approved = APPROVED[question.intent]["hi" if question.language == "hi" else "en"]
    return key, passage, approved, source, meta.get("checked_on")
