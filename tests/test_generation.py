import json
import unittest
import httpx
from app.api.contracts import Ask
from app.answers.generate import generate
from app.answers.retrieval import applicable
from app.ingest.catalogue import ROOT

class GenerationTests(unittest.TestCase):
    def setUp(self):
        self.b=next(b for b in json.loads((ROOT/"reports/disclosures.json").read_text())["blocks"] if b["id"]=="b009")
        self.q=Ask(language="hi",intent="ter",scheme_id=self.b["scheme"],plan="Direct Plan",reporting_period="2026-03")

    def answer(self, change=None):
        def respond(req):
            prompt=json.loads(json.loads(req.content)["messages"][1]["content"])
            result=prompt["approved"]
            if change: change(result)
            return httpx.Response(200,json={"choices":[{"message":{"content":json.dumps(result)}}]})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            return generate(self.q,"Index Fund",self.b,[self.b],client)

    def test_hindi_units_and_conditions(self):
        text=self.answer()
        for term in ["0.20%", "प्रति वर्ष", "डायरेक्ट", "अंतिम कारोबारी दिन"]: self.assertIn(term,text)

    def test_rejects_fabrications(self):
        for key,value in [("block_ids",["b999"]),("sentences",["0.41%"]),("url","https://example.invalid"),
                          ("sentences",["0.20%"])]:
            self.assertIsNone(self.answer(lambda result:result.update({key:value})))

    def test_cross_document_or_changed_text_abstains(self):
        for patch in [{"url":"https://example.invalid"},{"version":"bad"},{"text":"Changed footnote"}]:
            self.assertIsNone(generate(self.q,"",self.b,[dict(self.b,**patch)]))

    def test_holdout_scope(self):
        self.assertTrue(applicable(self.b,self.q,"2026-12-09",set()))
        for patch in [{"plan":"Regular Plan"},{"reporting_period":"2026-04"},{"reporting_period":None}]:
            self.assertFalse(applicable(self.b,self.q.model_copy(update=patch),"2026-12-09",set()))
