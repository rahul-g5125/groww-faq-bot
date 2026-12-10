"""Compare live API answers with independently fetched listing pages in both languages."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from app.ingest.catalogue import ROOT, read_registry
from app.ingest.groww import extract


def main():
    registry = read_registry()
    cat = json.loads((ROOT / "reports/catalogue.json").read_text())
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    cases, pages = [], {}
    with httpx.Client(timeout=45, base_url=os.getenv("APP_URL","http://127.0.0.1:8000")) as http:
        for src in registry["sources"]:
            if src["role"] != "Groww listing":
                continue
            scheme = next(s for s in cat["schemes"] if s["scope_name"] in src["schemes"])
            url = src["url"]
            page = http.get(url).raise_for_status()
            pages[url] = page.status_code
            for _, m in extract(page.content, src, scheme, today).values():
                cases.append((dict(scheme_id=m["scheme"],intent=m["field"],plan="Direct Plan"),
                              m["value"],url,m["reporting_date"] or None,"evidence_found"))
        cams = next(s for s in registry["sources"] if s["role"].startswith("CAMS"))
        pages[cams["url"]] = http.get(cams["url"],follow_redirects=True).status_code
        cases.append((dict(intent="statement",document_type="realised_capital_gains"),"CAMS",cams["url"],None,"evidence_found"))
        for kind in ("account","elss_tax"):
            cases.append((dict(intent="statement",document_type=kind),None,None,None,"insufficient_evidence"))
        cases.append((dict(scheme_id="icici_elss",intent="elss_lock_in",reporting_period="2026-05"),"3",
            "https://digitalfactsheet.icicipruamc.com/fact/pdf/fund-factsheet-for-may-2026.pdf#page=22","2026-05","evidence_found"))

        def check(item):
            lang,(fields,value,url,period,status) = item
            query = dict(language=lang,**fields)
            result = dict(query=query,expected=dict(value=value,url=url,period=period,status=status))
            try:
                reply = http.post("/api/ask",json=query).raise_for_status().json()
                result["actual"] = reply
                result["pass"] = (reply["status"]==status and reply["language"]==lang and
                    (value is None or value in " ".join(reply["sentences"])) and
                    (url is None or reply["source"]["url"]==url) and reply["source_date"].get("as_of")==period)
            except (httpx.HTTPError,KeyError,ValueError) as exc:
                result.update(error=str(exc), **{"pass":False})
            return result
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(check,((lang,c) for c in cases for lang in ("en","hi"))))
    report = dict(date=today,pages=pages,results=results)
    (ROOT/"reports/phase9-live.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    for lang in ("en","hi"):
        rows=[r for r in results if r["query"]["language"]==lang]
        print(lang,sum(r["pass"] for r in rows),"/",len(rows))
    return int(not all(r["pass"] for r in results) or not all(200 <= status < 300 for status in pages.values()))


if __name__=="__main__":
    raise SystemExit(main())
