"""Calibrate normalised squared-L2 distance on labelled English/Hindi passages."""
import json
import math
import httpx
from app.answers.retrieval import encoder, ROUTE
from app.ingest.catalogue import ROOT, save

CASES = [
    ("en","ICICI Prudential Nifty 50 Index Fund Direct Plan total expense ratio in March 2026","b009",True),
    ("hi","निफ्टी 50 इंडेक्स फंड डायरेक्ट प्लान मार्च 2026 का कुल व्यय अनुपात","b009",True),
    ("en","ICICI Prudential Liquid Fund scheme risk level September 2025","b003",True),
    ("hi","लिक्विड फंड सितंबर 2025 जोखिम स्तर","b003",True),
    ("en","How can I download a capital gains statement?","b009",False),
    ("hi","कैपिटल गेन स्टेटमेंट कैसे मिलेगा?","b003",False),
]
if __name__=="__main__":
    manifest=json.loads((ROOT/"reports/index.json").read_text())
    with httpx.Client(base_url="http://127.0.0.1:18000") as http:
        cid=http.get(ROUTE+"/"+manifest["collection"]).raise_for_status().json()["id"]
        rows=http.post(ROUTE+"/"+cid+"/get",json={"include":["embeddings","metadatas"]}).raise_for_status().json()
    vectors={json.loads(m["block_ids"])[0]:v for m,v in zip(rows["metadatas"],rows["embeddings"])}
    scored=[]
    for lang,query,block,positive in CASES:
        distance=math.dist(encoder().query(query),vectors[block])**2
        scored.append(dict(language=lang,query=query,block=block,positive=positive,distance=distance))
    good=max(r["distance"] for r in scored if r["positive"])
    bad=min(r["distance"] for r in scored if not r["positive"])
    threshold=round((good+bad)/2,4) if good<bad else round(good,4)
    save(ROOT/"app/answers/calibration.json",json.dumps(dict(collection=manifest["collection"],threshold=threshold,cases=scored),ensure_ascii=False,indent=2)+"\n")
    print("Calibration threshold",threshold)
