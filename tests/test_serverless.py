import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.contracts import Ask
from app.api.main import create_app
from app.answers.groww import indexed_record
from app.answers.safety import lookup
from app.storage import bundle


class ServerlessTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"EVIDENCE_MODE": "bundle"}))

    def test_export_has_no_live_release_pointer_or_usage_counts(self):
        with bundle.database().open("rb") as stream:
            self.assertEqual(stream.read(16), b"SQLite format 3\x00")
        import sqlite3
        with sqlite3.connect(bundle.database()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM published_snapshot").fetchone()[0], 0)
        self.assertGreater(len(bundle.evidence()["groww"]), 900)
        self.assertNotIn("query_embeddings", json.dumps(bundle.evidence()))

    def test_bundled_lookup_works_without_chroma_or_embedding_model(self):
        with patch("httpx.Client", side_effect=AssertionError("Network used")):
            row = indexed_record(bundle.database(), "icici_liquid-stamp-duty")
            self.assertIn("0.005%", row["metadatas"][0]["value"])
            self.assertIsNone(indexed_record(bundle.database(), "missing"))
            for intent in ("account_safety", "mutual_fund_education"):
                result = lookup(bundle.database(), Ask(language="hi", intent=intent))
                self.assertTrue(result)
                self.assertTrue(result[3]["url"].startswith("https://investor.sebi.gov.in/"))

    def test_api_uses_bundle_and_still_requires_model_confirmation(self):
        with TestClient(create_app()) as client:
            self.assertEqual(len(client.get("/api/catalogue").json()), 4)
            request = {"language": "en", "intent": "groww_fact",
                       "scheme_id": "icici_liquid", "fact_topic": "stamp_duty"}
            with patch("app.api.main.grounded", return_value=None):
                reply = client.post("/api/ask", json=request)
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.json()["status"], "insufficient_evidence")
            with patch("app.api.main.grounded", side_effect=lambda q,k,p,a:a):
                reply = client.post("/api/ask", json=request).json()
                self.assertEqual(reply["status"], "evidence_found")
                self.assertIn("0.005%", reply["sentences"][0])
                request["reporting_period"] = "2020-01"
                self.assertEqual(client.post("/api/ask", json=request).json()["status"], "insufficient_evidence")
