"""Daily public-source refresh. Run with python -m app.ingest.refresh."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shlex
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from app.answers.activate import activate
from app.answers.retrieval import ROUTE
from app.ingest import catalogue, disclosures, index
from app.ingest.catalogue import ROOT, read_registry, save
from app.runtime import EMBEDDING_REVISION, GROQ_MODEL
from app.storage.db import connect, initialize
from app.storage.releases import location, pin, pointer, publish


def load(path):
    return json.loads(path.read_text())


def write(path, data):
    save(path,json.dumps(data,ensure_ascii=False,indent=2)+"\n")


@contextmanager
def writer(database):
    with database.with_suffix(database.suffix+".refresh.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def reconcile(old,new):
    if new["observed_on"] < old["observed_on"]:
        raise ValueError("Identity observation regressed")
    def identities(c):
        return {s["id"]:{v["amfi_code"] for v in s["variants"]} for s in c["schemes"]}
    before, after = identities(old), identities(new)
    if before.keys()!=after.keys() or any(before[s]-after[s] for s in before):
        raise ValueError("Unexplained scheme or variant disappearance")


def latest_catalogue(client, registry, previous):
    url = previous["identity_source"]
    lines = disclosures.fetch(client,url,{url}).decode("utf-8-sig").splitlines()
    # Pick the most recent dated observation for an exact registered identity.
    names = set(registry["scheme_allowlist"])
    for identity in registry["identities"].values():
        names.update(a["name"] for a in identity.get("aliases",[]))
        names.add(identity.get("official_name",""))
    dates = []
    for line in lines:
        row = line.split(";")
        if len(row)==8 and row[3].rstrip(" -") in names:
            dates.append(datetime.strptime(row[-1],"%d-%b-%Y").date())
    if not dates:
        raise ValueError("AMFI identity list unreadable")
    day = max(dates)
    variants = catalogue.extract_variants(lines,registry,day)
    result = catalogue.build(registry,dict(source=url,observed_on=day.isoformat(),variants=variants))
    reconcile(previous,result)
    return result


def discover(client,registry):
    results, gaps = [], []
    registered = {s["url"] for s in registry["sources"]}
    for s in registry["sources"]:
        if s["ingestion_use"] not in {"disclosure_discovery","dated_row_discovery"}:
            continue
        url = s["url"]
        try:
            body = disclosures.fetch(client,url,{url,*s.get("redirect_urls",[])})
            soup = BeautifulSoup(body,"html.parser")
            for element in soup(["script","style","noscript"]):
                element.decompose()
            links = set()
            for a in soup.select("a[href]"):
                target = urljoin(url,a["href"]).split("#")[0]
                label = a.get_text(" ",strip=True)+" "+target
                if re.search(r"privacy|cookie",label,re.I):
                    continue
                if urlsplit(target).scheme=="https" and re.search(r"addend|notice|factsheet.*\.pdf|expense.*\.(?:xlsx?|csv)",label,re.I):
                    links.add(target)
            periods=[]
            for month,year in re.findall(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(?:\d{1,2},?\s+)?(20\d{2})\b",soup.get_text(" ",strip=True),re.I):
                periods.append(datetime.strptime(month+" "+year,"%B %Y").strftime("%Y-%m"))
            results.append({"url":url,"latest_visible_month":max(periods,default=None),"content_hash":hashlib.sha256(body).hexdigest(),"candidates":sorted(links)})
            if not soup.get_text(" ",strip=True) or not links:
                gaps.append({"url":url,"reason":"No readable disclosure index; verify the published list"})
            for link in sorted(links-registered-set(s.get("reviewed_out_of_scope",[]))):
                gaps.append({"url":url,"candidate":link,"reason":"Unreconciled disclosure link"})
        except (ValueError,httpx.HTTPError) as exc:
            gaps.append({"url":url,"reason":f"HTTP {exc.response.status_code}" if isinstance(exc,httpx.HTTPStatusError) else type(exc).__name__})
    return results,gaps


def validate_sample(db, manifest, http, embedder):
    cid=http.get(ROUTE+"/"+manifest["collection"]).raise_for_status().json()["id"]
    for scheme,field,query in [("icici_liquid","exit_load","Liquid Fund exit load"),
                               ("icici_balanced_advantage","exit_load","एग्जिट लोड की शर्तें")]:
        hits=http.post(ROUTE+"/"+cid+"/query",json={"query_embeddings":[embedder.query(query)],
            "where":{"$and":[{"scheme":scheme},{"field":field}]},"n_results":1,
            "include":["metadatas"]}).raise_for_status().json()
        meta=hits["metadatas"][0][0]
        if not db.execute("""SELECT 1 FROM index_chunk c JOIN chunk_parent_block p USING(parent_id)
            JOIN evidence_block e USING(version_id,block_id) JOIN source_version s ON s.id=e.version_id
            WHERE c.collection=? AND c.chunk_id=? AND c.parent_id=? AND s.url=? AND s.content_hash=?""",
            (manifest["collection"],hits["ids"][0][0],meta["parent_id"],meta["url"],meta["version"])).fetchone():
            raise ValueError("Representative query lost its source reference")


class BuildCache:
    """Reuse boundary proposals and local vectors only for identical inputs and models."""
    def __init__(self, directory, propose, encoder):
        self.directory = directory
        directory.mkdir(exist_ok=True)
        self.propose_model = propose
        self.encoder = encoder

    def cached(self, key, compute):
        digest = hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()
        path = self.directory / digest
        if path.exists():
            return load(path)
        result = compute()
        write(path,result)
        return result

    def propose(self, blocks):
        content = [{k:b.get(k) for k in ("id","field","locator","text","version")} for b in blocks]
        def validated():
            proposal = self.propose_model(blocks)
            if (not isinstance(proposal,list) or not all(isinstance(group,list) and group for group in proposal)
                    or [i for group in proposal for i in group] != [b["id"] for b in blocks]):
                raise ValueError("Invalid grouping")
            return proposal
        return self.cached(["group-v1",GROQ_MODEL,content],validated)

    def count(self, passage):
        return self.encoder.count(passage)

    def encode(self, passage):
        return self.cached(["passage-v1",EMBEDDING_REVISION,passage],lambda:self.encoder.encode(passage))


def check_months(discovery,registry,report):
    gaps=[]
    for item in discovery:
        source=next(s for s in registry["sources"] if s["url"]==item["url"])
        if source["role"]!="AMC factsheet" or not item["latest_visible_month"]:
            continue
        ids={registry["identities"][name]["id"] for name in source["schemes"]}
        periods=[b["reporting_period"][:7] for b in report["blocks"]
                 if b.get("scheme") in ids and b.get("reporting_period")]
        if max(periods,default="") < item["latest_visible_month"]:
            gaps.append({"url":item["url"],"reason":"Newer factsheet period needs reconciliation",
                         "period":item["latest_visible_month"]})
    return gaps


def refresh(database, public, chroma):
    registry = read_registry()
    prior = pin(database)
    previous = load((prior or ROOT/"reports")/"catalogue.json")
    release = uuid.uuid4().hex
    directory = location(database,release)
    directory.mkdir(parents=True)
    status = {"release":release,"started_at":datetime.now(timezone.utc).isoformat(),"status":"building","gaps":[]}
    latest = directory.parent/"latest-attempt.json"
    write(latest,status)
    try:
        discovery, gaps = discover(public,registry)
        status["gaps"].extend(gaps)
        write(directory/"discovery.json",discovery)
        try:
            cat = latest_catalogue(public,registry,previous)
        except (ValueError,httpx.HTTPError) as exc:
            status["gaps"].append({"url":previous["identity_source"],"reason":str(exc)})
            raise
        write(directory/"catalogue.json",cat)
        old_report = load((prior or ROOT/"reports")/"disclosures.json")
        old = {b["id"]:b for b in old_report["blocks"]}
        staged = directory/"evidence.db"
        rules=load(ROOT/"data/disclosure-rules.json")
        hashes={r["id"]:hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest() for r in rules}
        disclosures.run(staged,directory/"disclosures.json",public,catalogue=cat,previous=old,
                        rule_hashes=load(prior/"rule-hashes.json") if prior else {})
        write(directory/"rule-hashes.json",hashes)
        report=load(directory/"disclosures.json")
        successful = {b["url"]:b["checked_on"] for b in report["blocks"]}
        successful.update({item["url"]:report["checked_on"] for item in discovery
                           if not any(g["url"]==item["url"] for g in gaps)})
        successful[cat["identity_source"]] = report["checked_on"]
        for source in registry["sources"]:
            if source["url"] in successful:
                source["checked_on"] = successful[source["url"]]
        write(directory/"sources.json",registry)
        missing=old.keys()-{b["id"] for b in report["blocks"]}
        status["gaps"].extend({"url":old[i]["url"],"block":i,"reason":"Previously verified block missing"} for i in sorted(missing))
        status["source_failures"]=report["gaps"]
        status["gaps"].extend(check_months(discovery,registry,report))
        previously_missing={(g["url"],g.get("field")) for g in old_report["gaps"]}
        status["gaps"].extend(g for g in report["gaps"] if (g["url"],g.get("field")) not in previously_missing)
        write(directory/"coverage.json",{"identity_date":cat["observed_on"],"fields":report["fields"],
              "source_failures":report["gaps"],"reconciliation_gaps":status["gaps"]})
        if status["gaps"]:
            raise ValueError("Source reconciliation incomplete")
        fingerprint = hashlib.sha256(json.dumps([cat, registry, hashes, report, discovery, EMBEDDING_REVISION, GROQ_MODEL],
                                                 sort_keys=True).encode()).hexdigest()
        if prior and load(prior/"index.json").get("refresh_fingerprint") == fingerprint:
            status.update(status="unchanged", active_release=prior.name)
            return
        key=os.getenv("GROQ_API_KEY")
        if not key:
            for line in (ROOT/".env").read_text().splitlines() if (ROOT/".env").exists() else []:
                name,_,value=line.partition("=")
                if name.strip()=="GROQ_API_KEY":
                    key=shlex.split(value,comments=True)[0]
        embedder=index.LocalE5(Path(os.getenv("E5_MODEL_DIR",ROOT/".runtime/e5"/EMBEDDING_REVISION)))
        with closing(connect(staged)) as db:
            cache=BuildCache(directory.parent/"cache",index.groq_proposer(key),embedder)
            manifest=index.stage(db,registry,report,cache,cache.propose,chroma)
            if manifest["gaps"]:
                raise ValueError("Staged index has incomplete parents")
            validate_sample(db,manifest,chroma,embedder)
            activate(db,chroma,manifest)
            manifest["refresh_fingerprint"] = fingerprint
        write(directory/"index.json",manifest)
        publish(database,release)
        status["status"]="published"
    except BaseException as exc:
        status.update(status="failed",reason=str(exc)[:500])
        if not (directory/"coverage.json").exists():
            write(directory/"coverage.json",status)
        raise
    finally:
        write(directory/"attempt.json",status)
        write(latest,status)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback",action="store_true")
    args=parser.parse_args()
    db=Path(os.getenv("SQLITE_PATH",ROOT/".runtime/catalogue.db"))
    initialize(db,load(ROOT/"reports/catalogue.json"))
    try:
        with writer(db):
            root=location(db,"")
            last=root/"latest-attempt.json"
            if last.exists() and load(last)["status"]=="building":
                abandoned=load(last)
                abandoned["status"]="published" if pointer(db) and pointer(db)[0]==abandoned["release"] else "interrupted"
                write(location(db,abandoned["release"])/"attempt.json",abandoned)
                write(last,abandoned)
            if args.rollback:
                current=pointer(db)
                if not current or not current[1]:
                    parser.exit(1,"No previous release available\n")
                publish(db,current[1])
                print("Restored",current[1])
            else:
                with httpx.Client(timeout=30) as public,httpx.Client(base_url=os.getenv("CHROMA_URL","http://127.0.0.1:18000"),timeout=30) as chroma:
                    from app.ingest.groww import refresh_listings
                    from app.ingest.safety import refresh_safety
                    refresh_listings(db,public,chroma)
                    try:
                        refresh_safety(db,public,chroma)
                    except Exception as exc:
                        print(f"Safety guidance refresh failed ({type(exc).__name__}); continuing with scheme refresh")
                    refresh(db,public,chroma)
                print("Published",pointer(db)[0])
    except BlockingIOError:
        print("Another refresh holds the writer lock")
    except Exception as exc:
        parser.exit(1,f"Refresh failed ({type(exc).__name__}); inspect {location(db,'latest-attempt.json')}\n")


if __name__=="__main__":
    main()
