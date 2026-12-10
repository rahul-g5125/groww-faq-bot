"""Build the four-scheme catalogue from a dated AMFI identity extract."""

import argparse
import csv
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2]
HEADER = ("Scheme Code", "ISIN Div Payout/ ISIN Growth", "ISIN Div Reinvestment",
          "Scheme Name", "Plan", "Option", "Net Asset Value", "Date")
FIELD_GAPS = {
    "ter": "A dated total expense ratio for this plan and the applicable publication period is required.",
    "exit_load": "The operative redemption schedule and effective addenda require verification.",
    "minimum_sip": "Amount, purchase route, frequency and instalment conditions require verification.",
    "elss_lock_in": "Current applicability and operative scheme terms require verification.",
    "scheme_riskometer": "A current scheme risk label and its reporting period are required.",
    "primary_benchmark": "The latest applicable benchmark disclosure or notice requires verification.",
}
USES = {"identity_only", "listing_context", "skip_duplicate", "disclosure_discovery",
        "dated_row_discovery", "scheme_evidence_candidate", "require_textual_evidence",
        "consolidated_route_only", "education_only"}


def read_registry():
    registry = json.loads((ROOT / "sources.json").read_text())
    names = registry["scheme_allowlist"]
    identities = registry["identities"]
    if len(set(names)) != 4 or len(names) != 4 or set(names) != set(identities):
        raise ValueError("The allowlist and four scheme identities must agree")
    if len({scheme["id"] for scheme in identities.values()}) != 4:
        raise ValueError("Duplicate stable scheme ID")
    sources = {row["url"]: row for row in registry["sources"]}
    if len(sources) != len(registry["sources"]):
        raise ValueError("Duplicate registered URL")
    for source in sources.values():
        if source["ingestion_use"] not in USES or not set(source["schemes"]) <= set(names):
            raise ValueError(f"Invalid registry scope or use for {source['url']}")
        if source["ingestion_use"] == "skip_duplicate":
            target = sources[source["canonical_url"]]
            if target["schemes"] != source["schemes"] or target["ingestion_use"] == "skip_duplicate":
                raise ValueError("Invalid canonical source")
    return registry


def extract_variants(lines, registry, observed_on):
    """Read the AMFI export in memory. Retain identifiers only for the requested day."""
    rows = csv.reader(lines, delimiter=";")
    if tuple(next(rows, ())) != HEADER:
        raise ValueError("Unexpected AMFI header")
    aliases = {}
    for name, identity in registry["identities"].items():
        aliases[name] = name
        aliases[identity.get("official_name", name)] = name
        for alias in identity.get("aliases", []):
            aliases[alias["name"]] = name
    variants = {name: [] for name in registry["scheme_allowlist"]}
    codes = set()
    for row in rows:
        if len(row) < 4:
            continue
        scheme = aliases.get(row[3].rstrip(" -"))
        if scheme is None:
            continue
        if len(row) != len(HEADER):
            raise ValueError(f"Malformed AMFI row for {scheme}")
        code, payout, reinvestment, _, plan, option, _, reported = row
        if datetime.strptime(reported, "%d-%b-%Y").date() != observed_on:
            continue
        if not code.isdigit() or code in codes or not plan or not option:
            raise ValueError(f"Incomplete or duplicate AMFI variant for {scheme}")
        codes.add(code)
        variants[scheme].append(dict(amfi_code=code, plan=plan, option=option,
                                     isin_growth_or_payout=None if payout == "-" else payout,
                                     isin_reinvestment=None if reinvestment == "-" else reinvestment))
    missing = [name for name, items in variants.items() if not items]
    if missing:
        raise ValueError("Incomplete dated extract for " + ", ".join(missing))
    for items in variants.values():
        items.sort(key=lambda v: v["amfi_code"])
    return variants


def build(registry, snapshot):
    schemes = []
    sources = registry["sources"]
    if set(snapshot["variants"]) != set(registry["scheme_allowlist"]):
        raise ValueError("Snapshot must cover exactly the four approved schemes")
    if not any(s["url"] == snapshot["source"] and s["ingestion_use"] == "identity_only"
               for s in sources):
        raise ValueError("Unregistered identity source")
    observations = json.loads((ROOT / "data/disclosure-observations.json").read_text())
    for item in observations:
        if not any(source["url"] == item["source"].split("#")[0]
                   and item["scheme"] in source["schemes"]
                   and source["ingestion_use"] == "scheme_evidence_candidate" for source in sources):
            raise ValueError("Unregistered or out-of-scope disclosure observation")
    for name in registry["scheme_allowlist"]:
        variants = snapshot["variants"][name]
        if not variants:
            raise ValueError(f"No dated variants for {name}")
        scoped = [s for s in sources if name in s["schemes"] and s["ingestion_use"] != "skip_duplicate"]
        schemes.append({
            **registry["identities"][name], "scope_name": name,
            "name": registry["identities"][name].get("official_name", name), "variants": variants,
            "disclosure_observations": [item for item in observations if item["scheme"] == name],
            "sources_by_use": {use: [s["url"] for s in scoped if s["ingestion_use"] == use]
                               for use in sorted({s["ingestion_use"] for s in scoped})},
            "source_issues": [{"url": s["url"], "status": s["status"]} for s in scoped
                              if s["status"] != "readable"],
            "current_fields": {field: {"status": "unverified", "reason": reason}
                               for field, reason in FIELD_GAPS.items()},
        })
    return dict(observed_on=snapshot["observed_on"], identity_source=snapshot["source"],
                schemes=schemes, verification_gaps=registry["verification_gaps"])


def coverage(catalogue):
    schemes = catalogue["schemes"]
    counts = Counter(s["category"] for s in schemes)
    lines = ["# Scheme universe coverage", "", f"AMFI identity observation: {catalogue['observed_on']}.",
             "", f"Catalogue: {len(schemes)}/4 schemes. Observed variants: "
             f"{sum(len(s['variants']) for s in schemes)}. Each row below counts a scheme once.",
             "", "| Scheme | Category | Variants | Verified current fields |",
             "| --- | --- | ---: | ---: |"]
    for s in schemes:
        verified = sum(v["status"] == "verified" for v in s["current_fields"].values())
        lines.append(f"| {s['name']} | {s['category']} | {len(s['variants'])} | {verified}/{len(FIELD_GAPS)} |")
    lines.extend(["", "Each scoped category contains one expected scheme. Observed counts are "
                  + ", ".join(f"{category} ({count})" for category, count in counts.items()) + ".",
                  "", "## Variant coverage", "",
                  "The status applies to each of the six current fields for each observed variant. "
                  "The catalogue JSON records the individual field reasons and both published ISIN columns.",
                  "", "| Scheme ID | Plan | Published option | AMFI code | Current field status |",
                  "| --- | --- | --- | --- | --- |"])
    for s in schemes:
        for v in s["variants"]:
            lines.append(f"| {s['id']} | {v['plan']} | {v['option']} | {v['amfi_code']} | Unverified |")
    lines.extend(["", "## Evidence gaps", ""] + ["- " + g for g in catalogue["verification_gaps"]])
    issues = {issue["url"]: issue["status"] for scheme in schemes for issue in scheme["source_issues"]}
    lines.extend(["", "## Source issues", ""] + [f"- {status} — {url}" for url, status in issues.items()])
    return "\n".join(lines) + "\n"


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as f:
        f.write(content)
    Path(f.name).replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--amfi-file", type=Path, help="Build from the official eight-column AMFI export")
    parser.add_argument("--observed-on", type=date.fromisoformat, help="Exact AMFI row date YYYY-MM-DD")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    if bool(args.amfi_file) != bool(args.observed_on):
        parser.error("--amfi-file and --observed-on must be used together")
    registry = read_registry()
    snapshot = json.loads((ROOT / "data/amfi-identities.json").read_text())
    if args.amfi_file:
        with args.amfi_file.open(encoding="utf-8-sig", newline="") as f:
            variants = extract_variants(f, registry, args.observed_on)
        snapshot = dict(source=snapshot["source"], observed_on=args.observed_on.isoformat(), variants=variants)
    catalogue = build(registry, snapshot)
    existing = args.output_dir / "catalogue.json"
    if existing.exists():
        prior = json.loads(existing.read_text())
        for previous in prior["schemes"]:
            old_codes = {v["amfi_code"] for v in previous["variants"]}
            current = next(s for s in catalogue["schemes"] if s["id"] == previous["id"])
            if old_codes.difference(v["amfi_code"] for v in current["variants"]):
                parser.error("Variant disappeared. Review this observation in a separate output directory.")
        if prior["observed_on"] > catalogue["observed_on"]:
            parser.error("Use a separate output directory for an older observation.")
    report = coverage(catalogue)
    save(args.output_dir / "catalogue.json", json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n")
    save(args.output_dir / "coverage.md", report)
    print(report.splitlines()[4])


if __name__ == "__main__":
    main()
