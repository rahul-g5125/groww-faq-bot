import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app.answers.retrieval import applicable
from app.api.contracts import Ask
from app.ingest.catalogue import ROOT
from app.ingest.refresh import check_months, refresh, reconcile, writer
from app.storage.db import initialize
from app.storage.releases import pin, pointer, publish


class RefreshTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=Path(temp.name)/"catalogue.db"
        self.cat=json.loads((ROOT/"reports/catalogue.json").read_text())
        initialize(self.db,self.cat)

    def test_concurrent_writers_and_rollback(self):
        with writer(self.db):
            with self.assertRaises(BlockingIOError), writer(self.db):
                self.fail("second writer acquired lock")
        publish(self.db,"a")
        pinned=pin(self.db)
        publish(self.db,"b")
        self.assertEqual(pinned.name,"a")
        publish(self.db,pointer(self.db)[1])
        self.assertEqual(pin(self.db),pinned)

    def test_failed_crawl_preserves_active_release(self):
        with patch("app.ingest.refresh.discover",return_value=([],[])), patch(
            "app.ingest.refresh.latest_catalogue",side_effect=ValueError("AMFI unavailable")):
            with self.assertRaises(ValueError):
                refresh(self.db,None,None)
        self.assertIsNone(pointer(self.db))
        report=json.loads((self.db.parent/"catalogue.db.releases/latest-attempt.json").read_text())
        self.assertEqual(report["status"],"failed")
        self.assertEqual(report["gaps"][0]["url"],self.cat["identity_source"])

    def test_interruption_during_build(self):
        from app.ingest.refresh import load, write
        report=load(ROOT/"reports/disclosures.json")
        def staged(_,path,*args,**kwargs):
            write(path,report)
        with patch("app.ingest.refresh.discover",return_value=([],[])), patch(
            "app.ingest.refresh.latest_catalogue",return_value=self.cat), patch(
            "app.ingest.refresh.disclosures.run",side_effect=staged), patch(
            "app.ingest.refresh.index.LocalE5",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                refresh(self.db,None,None)
        self.assertIsNone(pin(self.db))
        self.assertEqual(load(self.db.parent/"catalogue.db.releases/latest-attempt.json")["status"],"failed")

    def test_missing_variant(self):
        newer=json.loads(json.dumps(self.cat))
        newer["schemes"][0]["variants"].pop()
        with self.assertRaises(ValueError):
            reconcile(self.cat,newer)

    def test_stale_period_cannot_become_current(self):
        meta=dict(field="ter",scheme="icici_liquid",measure="total",plan="Direct Plan",
                  reporting_period="2026-03",verified_through="2026-12-09",checked_on="2026-12-09")
        q=Ask(language="en",intent="ter",scheme_id="icici_liquid",plan="Direct Plan")
        self.assertFalse(applicable(meta,q,"2026-12-09",set()))
        from app.ingest.catalogue import read_registry
        reg=read_registry()
        src=next(s for s in reg["sources"] if s["role"]=="AMC factsheet")
        self.assertTrue(check_months([dict(url=src["url"],latest_visible_month="2026-12")],reg,{"blocks":[]}))

    def test_full_staging_promotion_noop_and_rollback(self):
        from contextlib import ExitStack
        from fastapi.testclient import TestClient
        from app.api.main import create_app
        from app.ingest.refresh import load, write
        from app.storage.db import connect
        from contextlib import closing
        import httpx

        original = load(ROOT/"reports/disclosures.json")
        payloads = {}
        def stage_evidence(path, report_path, *args, **kwargs):
            initialize(path,self.cat)
            write(report_path,original)
            with closing(connect(path)) as db, db:
                for b in original["blocks"]:
                    db.execute("INSERT OR IGNORE INTO source_version(url,content_hash,last_verified_on) VALUES(?,?,?)",
                               (b["url"],b["version"],b["checked_on"]))
                    v=db.execute("SELECT id FROM source_version WHERE url=? AND content_hash=?",(b["url"],b["version"])).fetchone()[0]
                    db.execute("INSERT INTO evidence_block VALUES(?,?,?,?,?)",(v,b["id"],b["scheme"],b["locator"],b["text"]))
                    db.execute("INSERT INTO disclosure_metadata VALUES(?,?,?)",(v,b["id"],json.dumps({k:w for k,w in b.items() if k!="text"})))
        def respond(req):
            route=req.url.path
            body=json.loads(req.content) if req.content else {}
            if route.endswith("/collections"):
                name=body["name"]
                payloads[name]=[]
                return httpx.Response(200,json={"id":name})
            parts=route.split("/")
            if parts[-1] in payloads:
                return httpx.Response(200,json={"id":parts[-1]})
            rows=payloads[parts[-2]]
            if parts[-1]=="add":
                rows.extend(zip(body["ids"],body["metadatas"]))
                result=True
            elif parts[-1]=="count":
                result=len(rows)
            elif parts[-1]=="get":
                result={"ids":[i for i,_ in rows]}
            else:
                scope={k:v for item in body["where"]["$and"] for k,v in item.items()}
                i,m=next((i,m) for i,m in rows if all(m.get(k)==v for k,v in scope.items()))
                result={"ids":[[i]],"metadatas":[[m]]}
            return httpx.Response(200,json=result)
        class Encoder:
            count=staticmethod(lambda t:len(t.split()))
            encode=staticmethod(lambda t:[1.0])
            query=encode
        with ExitStack() as stack:
            stack.enter_context(patch("app.ingest.refresh.latest_catalogue",return_value=self.cat))
            stack.enter_context(patch("app.ingest.refresh.discover",return_value=([],[])))
            stack.enter_context(patch("app.ingest.refresh.disclosures.run",side_effect=stage_evidence))
            stack.enter_context(patch("app.ingest.refresh.index.LocalE5",return_value=Encoder()))
            stack.enter_context(patch("app.ingest.refresh.index.groq_proposer",return_value=lambda bs:[[b["id"]] for b in bs]))
            http=stack.enter_context(httpx.Client(base_url="http://test",transport=httpx.MockTransport(respond)))
            client=stack.enter_context(TestClient(create_app(self.db)))
            refresh(self.db,None,http)
            active=pin(self.db)
            self.assertTrue((active/"coverage.json").exists())
            self.assertEqual(len(client.get("/api/catalogue").json()),4)
            refresh(self.db,None,http)
            self.assertEqual(pin(self.db),active)
            self.assertEqual(load(active.parent/"latest-attempt.json")["status"],"unchanged")
            self.assertEqual(len(payloads),1)
            publish(self.db,pointer(self.db)[1])
            self.assertIsNone(pin(self.db))
            self.assertTrue((active/"evidence.db").exists())
