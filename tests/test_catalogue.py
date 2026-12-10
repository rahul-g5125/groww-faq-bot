import io
import json
import unittest
from datetime import date

from app.ingest.catalogue import HEADER, ROOT, build, extract_variants, read_registry


class SchemeUniverseTests(unittest.TestCase):
    def setUp(self):
        self.registry = read_registry()
        self.snapshot = json.loads((ROOT / "data/amfi-identities.json").read_text())

    def test_registry_dispatch_keeps_tracking_urls_out(self):
        catalogue = build(self.registry, self.snapshot)
        self.assertEqual(4, len(catalogue["schemes"]))
        for scheme in catalogue["schemes"]:
            self.assertNotIn("skip_duplicate", scheme["sources_by_use"])
            self.assertEqual(len(scheme["sources_by_use"]["identity_only"]), 1)
            self.assertEqual(len(scheme["current_fields"]), 6)

    def test_exact_names_aliases_and_dates(self):
        names = list(self.registry["scheme_allowlist"])
        names[0] = self.registry["identities"][names[0]]["aliases"][0]["name"]
        rows = [";".join(HEADER)]
        for i, name in enumerate(names + ["ICICI Prudential Nifty 50 ETF"]):
            rows.append(f"{i};-;-;{name};Direct Plan;Growth;0;07-Dec-2026")
        rows.append(f"99;-;-;{names[1]};Direct Plan;IDCW;0;07-Dec-2022")
        result = extract_variants(io.StringIO("\n".join(rows)), self.registry, date(2026, 12, 7))
        self.assertEqual([1, 1, 1, 1], [len(items) for items in result.values()])

    def test_missing_scheme_cannot_publish(self):
        with self.assertRaisesRegex(ValueError, "Incomplete dated extract"):
            extract_variants([";".join(HEADER)], self.registry, date(2026, 12, 7))

    def test_unreadable_source_preserves_identity_and_records_gap(self):
        scheme = self.registry["scheme_allowlist"][0]
        url = self.registry["identities"][scheme]["name_source"].split("#")[0]
        source = next(row for row in self.registry["sources"] if row["url"] == url)
        source["status"] = "fetch_failed"
        catalogue = build(self.registry, self.snapshot)
        record = next(s for s in catalogue["schemes"] if s["scope_name"] == scheme)
        self.assertIn({"url": url, "status": "fetch_failed"}, record["source_issues"])
        self.assertEqual(record["variants"], self.snapshot["variants"][scheme])
