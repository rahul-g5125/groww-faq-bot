import io
import json
import logging
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from app.ingest.catalogue import read_registry
from app.ingest.chunks import digest
from contextlib import closing
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.runtime import GROQ_MODEL, check_model


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "facts.db"
        self.app = create_app(self.db)
        self.client = self.enterContext(TestClient(self.app))
        self.valid = {"language": "hi", "scheme_id": "icici_liquid", "intent": "exit_load"}

        references = {}
        for source in read_registry()["sources"]:
            ref = source.get("reviewed_reference")
            if ref:
                references["reference-" + digest([source["url"], ref])] = {"documents":[ref["en"]+"\n"+ref["hi"]]}
        self.enterContext(patch("app.api.main.indexed_record", side_effect=lambda db,key: references.get(key)))
        self.model = self.enterContext(patch("app.api.main.grounded", side_effect=lambda q,k,text,answer: answer))

    def test_groq_must_confirm_listing_before_returning_fact(self):
        listing = ("row", "NAV ₹10", "NAV ₹10", {"url":"https://groww.in/", "role":"Groww","checked_on":"2026-12-09"}, None)
        with patch("app.api.main.groww_lookup", return_value=listing):
            self.model.side_effect = None
            self.model.return_value = None
            reply = self.client.post("/api/ask", json=self.valid).json()
        self.model.assert_called_once()
        self.assertEqual(reply["status"], "insufficient_evidence")
        self.assertNotIn("₹10", str(reply["sentences"]))

    def test_contract_and_date(self):
        response = self.client.post("/api/ask", json={**self.valid, "plan": "Direct Plan", "option": "Growth"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "evidence_found")
        self.assertIn("0.0045%", " ".join(data["sentences"]))
        self.assertEqual(data["source_date"]["as_of"], "2025-10-24")
        self.assertEqual(data["language"], "hi")
        self.assertIn("last_verified_on", data["source_date"])
        self.assertTrue(data["source"]["url"].endswith("#page=4"))
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(response.headers["referrer-policy"], "no-referrer")

    def test_reviewed_references_respect_period_scheme_and_statement_channel(self):
        def reply(**fields):
            return self.client.post("/api/ask", json={"language": "en", **fields}).json()
        elss = dict(scheme_id="icici_elss", intent="elss_lock_in")
        self.assertIn("3 years", reply(**elss)["sentences"][0])
        self.assertEqual(reply(**elss, reporting_period="2026-04")["status"], "insufficient_evidence")
        self.assertEqual(reply(intent="elss_lock_in", scheme_id="icici_liquid")["status"], "insufficient_evidence")
        statement = dict(intent="statement", document_type="realised_capital_gains")
        self.assertIn("camsonline.com", reply(**statement)["source"]["url"])
        for channel in ("groww", "amc"):
            self.assertEqual(reply(**statement, channel=channel)["status"], "insufficient_evidence")

    def test_chroma_outage_and_recovery(self):
        with patch("app.api.main.groww_lookup", side_effect=httpx.ConnectError("offline")):
            response = self.client.post("/api/ask", json=self.valid)
            self.assertEqual(response.status_code, 503)
            self.model.assert_not_called()
        self.assertEqual(self.client.post("/api/ask", json=self.valid).json()["status"], "evidence_found")

    def test_scheme_clarification(self):
        reply = self.client.post("/api/ask", json={"language": "en", "intent": "ter"}).json()
        self.assertEqual(reply["status"], "clarification")
        self.assertEqual(len(reply["choices"]), 4)

    def test_supplemental_groww_fact_requires_a_bounded_topic(self):
        base = {"language": "en", "intent": "groww_fact", "scheme_id": "icici_liquid"}
        self.assertEqual(self.client.post("/api/ask", json=base).status_code, 422)
        self.assertEqual(self.client.post("/api/ask", json={
            **base, "intent": "exit_load", "fact_topic": "groww_rating"}).status_code, 422)
        self.assertEqual(self.client.post("/api/ask", json={
            **base, "fact_topic": "unlisted_topic"}).status_code, 422)

    def test_supplemental_groww_fact_returns_reviewed_answer(self):
        source = {"url": "https://groww.in/mutual-funds/icici-prudential-liquid-fund-direct-plan-growth",
                  "role": "Groww listing", "checked_on": "2026-12-10"}
        listing = ("row", "Groww rating: 5/5", "Groww rating: 5/5", source, None)
        with patch("app.api.main.groww_lookup", return_value=listing):
            reply = self.client.post("/api/ask", json={
                "language": "en", "intent": "groww_fact",
                "scheme_id": "icici_liquid", "fact_topic": "groww_rating"}).json()
        self.assertEqual(reply["status"], "evidence_found")
        self.assertEqual(reply["sentences"], ["Groww rating: 5/5"])
        self.assertEqual(reply["source"]["title"], "Groww listing")
        self.assertEqual(self.model.call_args.args[1], "row")

    def test_guidance_intents_do_not_require_scheme(self):
        source = {"url": "https://investor.sebi.gov.in/secure_ur_inv_account.html",
                  "role": "SEBI account safety", "checked_on": "2026-12-08"}
        approved = "SEBI advises never to share your trading password."
        guidance = ("safety-row", "SEBI account safety: Never Share Your Password.", approved, source,
                    "2026-12-08")
        with patch("app.api.main.guidance_lookup", return_value=guidance):
            reply = self.client.post("/api/ask",
                                     json={"language": "en", "intent": "account_safety"}).json()
        self.assertEqual(reply["status"], "evidence_found")
        self.assertEqual(reply["sentences"], [approved])
        self.assertEqual(reply["source"]["title"], "SEBI account safety")
        self.assertEqual(reply["source_date"]["last_verified_on"], "2026-12-08")
        self.assertEqual(self.model.call_args.args[1], "safety-row")
        with patch("app.api.main.guidance_lookup", return_value=None):
            reply = self.client.post("/api/ask", json={
                "language": "en", "intent": "mutual_fund_education",
                "scheme_id": "icici_liquid", "plan": "Direct Plan"})
        self.assertEqual(reply.status_code, 422)

    def test_generic_errors_with_no_payload_or_identifier_retention(self):
        marker = "private-example@example.invalid"
        data = [marker, {"question": marker}, {**self.valid, "language": marker},
                {**self.valid, "scheme_id": "unlisted"}, {**self.valid, "option": "Cumulative"},
                {**self.valid, "document_type": "account"}, {**self.valid, "reporting_period": "2026-13"}]
        captured = io.StringIO()
        handler = logging.StreamHandler(captured)
        logger = logging.getLogger()
        logger.addHandler(handler)
        try:
            for body in data:
                reply = self.client.post("/api/ask", json=body)
                self.assertEqual((reply.status_code, reply.json()), (422, {"error": "invalid_request"}))
            reply = self.client.post("/api/ask", content=marker, headers={"content-type": "application/json"})
            self.assertEqual(reply.json(), {"error": "invalid_request"})
        finally:
            logger.removeHandler(handler)
        self.assertNotIn(marker, captured.getvalue())
        with closing(sqlite3.connect(self.db)) as db:
            self.assertNotIn(marker, "\n".join(db.iterdump()))
            self.assertEqual(db.execute("SELECT total FROM service_count WHERE outcome='invalid'").fetchone(), (8,))

    def test_query_and_form_rejected(self):
        self.assertEqual(self.client.post("/api/ask?text=example", json=self.valid).status_code, 422)
        self.assertEqual(self.client.post("/api/ask", data=self.valid).status_code, 422)

    def test_restart_preserves_counts_and_catalogue(self):
        self.client.post("/api/ask", json=self.valid)
        with TestClient(create_app(self.db)) as second:
            self.assertEqual(len(second.get("/api/catalogue").json()), 4)
        with closing(sqlite3.connect(self.db)) as db:
            for table, size in [("scheme", 4), ("variant", 22), ("field_verification", 24), ("active_index", 0)]:
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone(), (size,))
            self.assertEqual(db.execute("SELECT total FROM retrieval_count").fetchone(), (1,))

    def test_model_probe(self):
        def probe(request):
            self.assertEqual(json.loads(request.content)["model"], GROQ_MODEL)
            return httpx.Response(200, json={"choices": [{}]})
        self.assertTrue(check_model("example-key", httpx.MockTransport(probe))[0])
        for status in [401, 404, 429]:
            ok, message = check_model("example-key", httpx.MockTransport(lambda _: httpx.Response(status)))
            self.assertFalse(ok)
            self.assertIn(GROQ_MODEL, message)
            self.assertNotIn("example-key", message)
        self.assertFalse(check_model(None)[0])
