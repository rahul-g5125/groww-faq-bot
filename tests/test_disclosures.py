import io
import unittest

import httpx
from openpyxl import Workbook

from app.ingest.disclosures import extract, fetch, select


class DisclosureTests(unittest.TestCase):
    def test_redirect_checked_before_second_request(self):
        visited = []
        def respond(request):
            visited.append(str(request.url))
            return httpx.Response(302, headers={"location": "https://unregistered.invalid/data"})
        url = "https://official.invalid/disclosure"
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            with self.assertRaises(ValueError):
                fetch(client, url, {url})
        self.assertEqual(visited, [url])

    def test_structured_plan_and_footnote(self):
        data = b"Plan,TER,Note\nDirect,0.5%,Through March\nRegular,1%,Through March\n"
        rule = dict(format="csv", headers=["Plan","TER","Note"], match={"Plan":"Direct"},
                    pattern=r"Plan: Direct \| TER: 0.5%", notes=["Note: Through March"])
        self.assertEqual(extract(data, rule), "Plan: Direct | TER: 0.5% Note: Through March")
        with self.assertRaises(ValueError):
            extract(data.replace(b"Through March", b""), rule)

    def test_spreadsheet_ambiguous_rows_abstain(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Plan", "Amount"])
        sheet.append(["Regular", 500])
        sheet.append(["Regular", 1000])
        raw = io.BytesIO()
        workbook.save(raw)
        rule = dict(format="xlsx", sheet=sheet.title, headers=["Plan", "Amount"],
                    match={"Plan": "Regular"}, pattern=".+")
        with self.assertRaisesRegex(ValueError, "one matching variant"):
            extract(raw.getvalue(), rule)

    def test_statement_directory_requires_exact_destination(self):
        rule = dict(format="html", selector="li", url="https://directory.invalid/",
                    destination="https://registrar.invalid/consolidated", pattern="Consolidated gains")
        with self.assertRaisesRegex(ValueError, "one attributable"):
            extract(b'<li>Consolidated gains <a href="/provider-account">Open</a></li>', rule)

    def test_rejects_private_and_performance_spans(self):
        rule = dict(format="html",selector="p",pattern=".+")
        for text in ["Please use sample@example.test", "CAGR 5%", "Illustration of a personal holding"]:
            with self.assertRaises(ValueError):
                extract(f"<p>{text}</p>".encode(), rule)

    def test_riskometer_image_without_text_requires_abstention(self):
        rule = dict(format="html", selector="section", pattern=r"Risk level: (?:Very high|High|Moderate|Low)")
        with self.assertRaisesRegex(ValueError, "one attributable"):
            extract(b'<section>Scheme riskometer<img src="dial.png" alt=""></section>', rule)

    def test_freshness_plan_conflict_and_measure(self):
        block = dict(id="1", field="ter", scheme="liquid",plan="Direct Plan",measure="total",
                     authority=2, text="row A", reporting_period="2026-01-30",verified_through="2026-02-01")
        def current(rows, plan="Direct Plan", day="2026-01-31"):
            return select(rows,"ter","liquid","123",day,plan)
        self.assertEqual(current([block]),block)
        self.assertIsNone(current([block],"Regular Plan"))
        self.assertIsNone(current([block],day="2026-02-02"))
        self.assertIsNone(current([dict(block,measure="base")]))
        self.assertIsNone(current([block,dict(block,id="2",text="row B")]))

    def test_amendment_and_missing_field(self):
        term = dict(id="base",scheme="liquid",field="exit_load",authority=3,text="old schedule",
                    scheme_wide=True,verified_through="2026-12-31")
        amended = dict(term,id="amended",authority=2,text="new schedule",effective_on="2026-05-01",supersedes=["base"])
        blocks = [term,amended]
        self.assertEqual(select(blocks,"exit_load","liquid",None,"2026-04-30"),term)
        self.assertEqual(select(blocks,"exit_load","liquid",None,"2026-05-01"),amended)
        self.assertIsNone(select(blocks,"minimum_sip","liquid",None,"2026-05-01"))
