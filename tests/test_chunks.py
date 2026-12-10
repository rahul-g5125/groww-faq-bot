import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import httpx

from app.ingest.catalogue import ROOT, read_registry
from app.ingest.chunks import boundaries, eligible_sections, passage_parts, recover_parent
from app.ingest.index import stage
from app.storage.db import connect, initialize


class ChunkTests(unittest.TestCase):
    def test_invalid_grouping_retries_once(self):
        calls = []
        blocks = [{"id":"a"},{"id":"b"}]
        def invalid(_):
            calls.append(1)
            return [["b","a"]]
        self.assertEqual(boundaries(blocks, invalid), ([["a"],["b"]], True))
        self.assertEqual(len(calls),2)

    def test_plan_projection_preserves_source_and_footnote(self):
        report = json.loads((ROOT/"reports/disclosures.json").read_text())
        b = next(b for b in report["blocks"] if b["field"] == "ter")
        passage, = passage_parts([b], lambda s:len(s.split()))
        self.assertIn("Direct : 0.20% p. a.",passage)
        self.assertIn("last business day",passage)
        self.assertNotIn("0.41%",passage)
        self.assertIn("0.41%", b["text"])

    def test_oversized_atomic_row_abstains(self):
        with self.assertRaisesRegex(ValueError,"Oversized"):
            passage_parts([dict(field="minimum_sip",text="row "*513)],lambda s:len(s.split()))

    def test_scoped_staging_and_parent_recovery(self):
        registry = read_registry()
        catalogue = json.loads((ROOT/"reports/catalogue.json").read_text())
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"db"
            initialize(path,catalogue)
            with closing(connect(path)) as db, db:
                source = next(s for s in registry["sources"] if s["role"]=="AMFI scheme summary")
                blocks = []
                db.execute("INSERT INTO source_version(id,url,content_hash,last_verified_on) VALUES(1,?,'v','2026-01-31')",(source["url"],))
                for n in range(2):
                    b = dict(id=f"row{n}", url=source["url"],version="v",scheme="icici_balanced_advantage",
                             field="exit_load", section_id="schedule", locator=f"page {n+1}",
                             context=["Days since allotment | Rate (%)","Shared exception applies"],
                             text=(f"Tier {n} " * 160).strip(), checked_on="2026-01-31")
                    db.execute("INSERT INTO evidence_block VALUES(1,?,?,?,?)",
                               (b["id"],b["scheme"],b["locator"],b["text"]))
                    db.execute("INSERT INTO disclosure_metadata VALUES(1,?,?)",
                               (b["id"],json.dumps({k:v for k,v in b.items() if k!="text"})))
                    blocks.append(b)
                for use in ("skip_duplicate","listing_context","disclosure_discovery","dated_row_discovery"):
                    excluded = next(s for s in registry["sources"] if s["ingestion_use"] == use)
                    blocks.append(dict(blocks[0],url=excluded["url"]))
                self.assertEqual(len(eligible_sections(db,registry,{"blocks":blocks})),1)
                stored = {}
                def respond(req):
                    if req.url.path.endswith("/add"):
                        stored.update(json.loads(req.content))
                        return httpx.Response(201,json=True)
                    if req.url.path.endswith("/count"):
                        return httpx.Response(200,json=len(stored["ids"]))
                    return httpx.Response(200,json={"id":"test"})
                class Encoder:
                    count = staticmethod(lambda s: len(s.split()))
                    encode = staticmethod(lambda s: [1.0])
                with httpx.Client(base_url="http://chroma",transport=httpx.MockTransport(respond)) as http:
                    result=stage(db,registry,{"blocks":blocks},Encoder(),lambda _: [["row0","row1"]],http)
                self.assertEqual(result["passages"],2)
                for text,meta in zip(stored["documents"],stored["metadatas"]):
                    self.assertLessEqual(Encoder.count(text),512)
                    self.assertIn("Shared exception applies",text)
                    original = recover_parent(db,meta["parent_id"])
                    self.assertEqual([r["text"] for r in original],[b["text"] for b in blocks[:2]])
                    self.assertEqual([r["locator"] for r in original],["page 1","page 2"])
