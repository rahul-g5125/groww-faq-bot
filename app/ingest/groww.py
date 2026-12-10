"""Index the four canonical Groww Direct Growth listings as dated observations."""
import json
import os
import re
import uuid
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from app.answers.retrieval import ROUTE
from app.ingest.catalogue import ROOT, read_registry
from app.ingest.chunks import digest
from app.ingest.disclosures import PRIVATE, fetch
from app.ingest.index import LocalE5
from app.runtime import EMBEDDING_REVISION
from app.storage.db import connect, initialize

LABELS = {
    "nav": ("NAV per unit", "प्रति यूनिट NAV"),
    "aum": ("Fund size", "फ़ंड का आकार"),
    "minimum_sip": ("Minimum SIP instalment", "न्यूनतम SIP किस्त"),
    "minimum_lumpsum": ("Minimum lump sum", "न्यूनतम एकमुश्त निवेश"),
    "ter": ("Expense ratio", "व्यय अनुपात"),
    "primary_benchmark": ("Benchmark", "बेंचमार्क"),
    "scheme_riskometer": ("Risk level", "जोखिम स्तर"),
    "fund_managers": ("Listed fund managers", "सूचीबद्ध फ़ंड प्रबंधक"),
    "category": ("Category", "श्रेणी"),
    "exit_load": ("Exit load", "एग्ज़िट लोड"),
    "elss_lock_in": ("Lock-in", "लॉक-इन"),
    "launch_date": ("Plan launch date", "प्लान लॉन्च की तारीख"),
    "top_holdings": ("Five largest disclosed holdings", "पाँच सबसे बड़ी प्रकाशित होल्डिंग"),
}

# Bounded topics served from supplemental Groww records.  The tuple is
# (record suffix, metadata field, English label, Hindi label).
FACT_RECORDS = {
    "groww_rating": ("rating", "groww_rating", "Groww rating", "Groww रेटिंग"),
    "sector_allocation": ("sector-allocation", "sector_allocation", "Sector allocation", "सेक्टर आवंटन"),
    "stamp_duty": ("stamp-duty", "stamp_duty", "Stamp duty on purchase", "खरीद पर स्टांप ड्यूटी"),
    "portfolio_turnover": ("portfolio-turnover", "portfolio_turnover", "Portfolio turnover", "पोर्टफोलियो टर्नओवर"),
    "base_expense_ratio": ("base-expense-ratio", "base_expense_ratio", "Base expense ratio", "बेस व्यय अनुपात"),
    "fund_house": ("fund-house", "fund_house", "Fund house", "फ़ंड हाउस"),
    "registrar": ("registrar", "registrar", "Registrar and transfer agent", "रजिस्ट्रार और ट्रांसफर एजेंट"),
    "investment_objective": ("objective", "description", "Investment objective", "निवेश का उद्देश्य"),
    "minimum_additional_investment": ("minimum-additional", "minimum_additional_investment",
                                      "Minimum additional investment", "न्यूनतम अतिरिक्त निवेश"),
    "minimum_withdrawal": ("minimum-withdrawal", "minimum_withdrawal", "Minimum withdrawal", "न्यूनतम निकासी"),
    "sip_allowed": ("sip-allowed", "sip_allowed", "SIP availability", "SIP उपलब्धता"),
    "lumpsum_allowed": ("lumpsum-allowed", "lumpsum_allowed", "Lump-sum availability", "एकमुश्त निवेश उपलब्धता"),
    "stp": ("stp", "stp", "STP details", "STP विवरण"),
    "swp": ("swp", "swp", "SWP details", "SWP विवरण"),
    "nfo": ("nfo", "nfo", "NFO details", "NFO विवरण"),
    "documents": ("documents", "documents", "Published documents", "प्रकाशित दस्तावेज़"),
    "how_to_invest": ("faq-invest", "how_to_invest", "How to invest (Groww FAQ)", "निवेश कैसे करें (Groww FAQ)"),
    "how_to_redeem": ("faq-redeem", "how_to_redeem", "How to redeem (Groww FAQ)", "भुनाने का तरीका (Groww FAQ)"),
    "sip_and_lumpsum": ("faq-sip-lumpsum", "sip_and_lumpsum",
                        "SIP and lump sum (Groww FAQ)", "SIP और एकमुश्त (Groww FAQ)"),
    "pe_pb_ratio": ("faq-pe-pb", "pe_pb_ratio", "PE and PB ratio (Groww FAQ)", "PE और PB अनुपात (Groww FAQ)"),
}

FAQ_MATCHES = {
    "how_to_invest": "how to invest",
    "how_to_redeem": "how to redeem",
    "sip_and_lumpsum": "sip and lump sum",
    "pe_pb_ratio": "pe and pb ratio",
}


def _clean(value):
    if value is None:
        return ""
    return " ".join(re.sub(r"<[^>]+>", " ", str(value)).split())


def _date(value):
    return str(value)[:10] if value else ""


def _ist_date(value):
    if not value:
        return ""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(
            ZoneInfo("Asia/Kolkata")).date().isoformat()
    except ValueError:
        return _date(value)


def _rupees(value):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return _clean(value)
    return f"₹{amount:,.0f}" if amount.is_integer() else f"₹{amount:,.2f}"


def _add(rows, key, doc, metadata):
    doc = " ".join(str(doc).split()).rstrip(".") + "."
    if not doc or PRIVATE.search(doc):
        return
    if len(doc) > 1800:
        doc = doc[:1800].rsplit(" ", 1)[0].rstrip(".") + "."
    if key in rows:
        key += "-" + digest([doc])[:8]
    rows[key] = (doc, {k: v for k, v in metadata.items() if v not in (None, "", [])})


def _extra_records(data, source, scheme, checked, registry, faqs=None):
    """Capture the public scheme profile, costs, portfolio, history and sources."""
    rows = {}
    sid = scheme["id"]
    name = _clean(data.get("scheme_name")) or scheme["scope_name"]

    def add(key, doc, field, **extra):
        metadata = dict(scheme=sid, field=field, url=source["url"], plan="Direct Plan",
                        option="Growth", checked_on=checked)
        metadata.update(extra)
        _add(rows, f"{sid}-{key}", doc, metadata)

    profile = {
        "fund house": data.get("fund_house"),
        "category": data.get("category"),
        "sub-category": data.get("sub_category"),
        "plan": data.get("plan_type"),
        "option": data.get("scheme_type"),
        "launch date": data.get("launch_date"),
        "allotment date": data.get("allotment_date"),
        "AMFI scheme code": data.get("scheme_code"),
        "ISIN": data.get("isin"),
        "RTA scheme code": data.get("rta_scheme_code"),
        "registrar": data.get("registrar_agent"),
        "benchmark": data.get("benchmark_name"),
        "product code": data.get("prod_code"),
    }
    summary = "; ".join(f"{key} {_clean(value)}" for key, value in profile.items() if _clean(value))
    if summary:
        add("profile", f"{name} | Scheme profile: {summary}.", "profile",
            record_type="profile", section="Scheme profile")

    description = _clean(data.get("description"))
    if description:
        add("objective", f"{name} | Investment objective: {description}", "description",
            record_type="description", section="Investment objective", value=description)

    expense_rows = data.get("historic_fund_expense") or []
    latest_expense = max(expense_rows, key=lambda row: row.get("as_on_date", "")) if expense_rows else {}
    costs = []
    if _clean(data.get("expense_ratio")):
        costs.append(f"total expense ratio {float(data['expense_ratio']):.2f}% p.a.")
    if _clean(data.get("base_expense_ratio")):
        costs.append(f"base expense ratio {float(data['base_expense_ratio']):.2f}% p.a.")
    if _clean(data.get("stamp_duty")):
        costs.append(f"stamp duty {_clean(data['stamp_duty'])}")
    exit_note = _clean(data.get("exit_load"))
    if exit_note:
        costs.append(exit_note if exit_note.lower().startswith("exit load")
                    else f"exit load {exit_note}")
    if data.get("portfolio_turnover") is not None:
        costs.append(f"portfolio turnover {float(data['portfolio_turnover']):.2f}%")
    def clause(part):
        part = part.strip()
        return part[:-1] if part.endswith(".") and not part.endswith(("p.a.", "etc.")) else part

    if costs:
        add("costs", f"{name} | Costs: " + "; ".join(clause(part) for part in costs) + ".", "costs",
            record_type="costs", section="Exit load, stamp duty and tax",
            reporting_date=_date(latest_expense.get("as_on_date")))

    stamp = _clean(data.get("stamp_duty"))
    if stamp:
        add("stamp-duty", f"{name} | Stamp duty on purchase: {stamp}.", "stamp_duty",
            record_type="costs", section="Stamp duty", value=stamp)
    if data.get("portfolio_turnover") is not None:
        turnover = f"{float(data['portfolio_turnover']):.2f}%"
        add("portfolio-turnover", f"{name} | Portfolio turnover: {turnover}.", "portfolio_turnover",
            record_type="costs", section="Portfolio turnover", value=turnover)
    if _clean(data.get("base_expense_ratio")):
        base = f"{float(data['base_expense_ratio']):.2f}% p.a."
        add("base-expense-ratio", f"{name} | Base expense ratio: {base}.", "base_expense_ratio",
            record_type="costs", section="Base expense ratio", value=base)

    minimums = {
        "minimum one-time investment": data.get("min_investment_amount"),
        "minimum SIP instalment": data.get("min_sip_investment"),
        "maximum SIP instalment": data.get("max_sip_investment"),
        "minimum additional investment": data.get("mini_additional_investment"),
        "minimum withdrawal": data.get("min_withdrawal"),
        "SIP multiplier": data.get("sip_multiplier"),
        "purchase multiplier": data.get("purchase_multiplier"),
    }
    minimum_text = "; ".join(f"{key} {value}" for key, value in minimums.items() if value not in (None, ""))
    if minimum_text:
        add("minimums", f"{name} | Minimum investments: {minimum_text}.", "minimums",
            record_type="minimums", section="Minimum investments")

    additional = data.get("mini_additional_investment")
    if additional not in (None, ""):
        add("minimum-additional", f"{name} | Minimum additional investment: {_rupees(additional)}.",
            "minimum_additional_investment", record_type="minimums", section="Minimum additional investment",
            value=_rupees(additional))
    withdrawal = data.get("min_withdrawal")
    if withdrawal not in (None, ""):
        add("minimum-withdrawal", f"{name} | Minimum withdrawal: {_rupees(withdrawal)}.",
            "minimum_withdrawal", record_type="minimums", section="Minimum withdrawal",
            value=_rupees(withdrawal))

    def yes(value):
        return "yes" if value else "no"

    features = (
        f"SIP allowed {yes(data.get('sip_allowed'))}; lump sum allowed {yes(data.get('lumpsum_allowed'))}; "
        f"available for investment {yes(data.get('available_for_investment'))}; closed scheme {yes(data.get('closed_scheme'))}; "
        f"documents required {yes(data.get('doc_required'))}; switch allowed {yes(data.get('switch_flag'))}; "
        f"STP enabled {yes(data.get('stp_flag'))}; SWP enabled {yes(data.get('swp_flag'))}; "
        f"Groww rating {_clean(data.get('groww_rating')) or 'not published'}/5; "
        f"NFO risk {_clean(data.get('nfo_risk')) or 'not published'}."
    )
    add("features", f"{name} | Scheme features: {features}", "features",
        record_type="features", section="Scheme features")

    rating = _clean(data.get("groww_rating"))
    if rating:
        add("rating", f"{name} | Groww rating: {rating}/5.", "groww_rating",
            record_type="rating", section="Groww rating", value=f"{rating}/5")
    add("sip-allowed", f"{name} | SIP availability: {yes(data.get('sip_allowed'))}.", "sip_allowed",
        record_type="features", section="SIP availability", value=yes(data.get("sip_allowed")))
    add("lumpsum-allowed", f"{name} | Lump-sum availability: {yes(data.get('lumpsum_allowed'))}.",
        "lumpsum_allowed", record_type="features", section="Lump-sum availability",
        value=yes(data.get("lumpsum_allowed")))

    lock = data.get("lock_in") or {}
    lock_parts = [f"{lock[unit]} {unit}" for unit in ("years", "months", "days") if lock.get(unit)]
    if lock_parts:
        add("lock-in", f"{name} | Lock-in: {', '.join(lock_parts)}.", "lock_in",
            record_type="lock_in", section="Lock-in")

    amc = data.get("amc_info") or {}
    amc_parts = []
    for label, key in (("name", "name"), ("address", "address"), ("website", "vro_website"),
                       ("launch date", "launch_date"), ("rank", "rank"), ("AUM", "aum")):
        value = _clean(amc.get(key))
        if key == "launch_date" and value:
            value = _ist_date(value)
        if key == "aum" and value:
            try:
                value = f"₹{float(value):,.2f} crore"
            except ValueError:
                pass
        if value:
            amc_parts.append(f"{label} {value}")
    if amc_parts:
        add("fund-house", f"{name} | Fund house: " + "; ".join(amc_parts) + ".", "fund_house",
            record_type="fund_house", section="Fund house", value="; ".join(amc_parts))

    rta = data.get("rta_details") or {}
    rta_parts = [f"{label} {_clean(rta.get(key))}" for label, key in (
        ("RTA", "rta_name"), ("custodian", "custodian_name"), ("address", "address"),
        ("website", "website")) if _clean(rta.get(key))]
    if rta_parts:
        add("registrar", f"{name} | Registrar and transfer agent: " + "; ".join(rta_parts) + ".",
            "registrar", record_type="registrar", section="Registrar", value="; ".join(rta_parts))

    for key, label in (("stp_details", "STP"), ("swp_details", "SWP")):
        details = data.get(key) or {}
        parts = []
        for detail_key, detail_value in details.items():
            if detail_key.endswith("_dates") or detail_value in (None, "", [], False, 0):
                continue
            parts.append(f"{detail_key} {detail_value}")
        if parts:
            add(key.replace("_details", ""), f"{name} | {label} details: " + "; ".join(parts) + ".",
                key.replace("_details", ""), record_type=key.replace("_details", ""),
                section=f"{label} details", value="; ".join(parts))

    nfo = [item for item in (data.get("investment_date_configs") or [])
           if item.get("scheme_type") == "NFO"]
    if nfo or data.get("nfo_risk"):
        parts = [f"NFO risk {_clean(data.get('nfo_risk'))}"] if data.get("nfo_risk") else []
        for item in nfo:
            for key in ("sip_start_date_time", "sip_end_date_time",
                        "lumpsum_start_date_time", "lumpsum_end_date_time"):
                if item.get(key):
                    parts.append(f"{key} {_ist_date(item[key])}")
        add("nfo", f"{name} | NFO details: " + "; ".join(parts) + ".", "nfo",
            record_type="nfo", section="NFO", value="; ".join(parts))

    links = {
        "AMC page": data.get("amc_page_url"),
        "SID/AMC downloads": data.get("sid_url"),
        "brochure": data.get("brochure_link"),
        "scheme information": data.get("scheme_info_link"),
    }
    link_text = "; ".join(f"{label} {url}" for label, url in links.items() if url)
    if link_text:
        add("documents", f"{name} | Published documents: {link_text}.", "documents",
            record_type="documents", section="Documents", value=link_text)

    holdings = data.get("holdings") or []
    if holdings:
        latest = max((item.get("portfolio_date") or "" for item in holdings), default="")
        current = [item for item in holdings if (item.get("portfolio_date") or "") == latest] or holdings
        by_nature = defaultdict(float)
        by_sector = defaultdict(float)
        for item in current:
            by_nature[_clean(item.get("nature_name")) or "Other"] += float(item.get("corpus_per") or 0)
            by_sector[_clean(item.get("sector_name")) or "Other"] += float(item.get("corpus_per") or 0)
        largest = sorted(current, key=lambda item: float(item.get("corpus_per") or 0), reverse=True)[:10]
        mix = ", ".join(f"{key} {value:.2f}%" for key, value in
                        sorted(by_nature.items(), key=lambda pair: pair[1], reverse=True))
        sectors = ", ".join(f"{key} {value:.2f}%" for key, value in
                            sorted(by_sector.items(), key=lambda pair: pair[1], reverse=True)[:8])
        top = ", ".join(f"{_clean(item.get('company_name'))} ({float(item.get('corpus_per') or 0):.2f}%)"
                        for item in largest)
        add("portfolio-summary",
            f"{name} | Portfolio as of {_ist_date(latest)}: {len(current)} holdings. "
            f"Asset mix: {mix}. Sector mix: {sectors}. Largest holdings: {top}.",
            "portfolio_summary", record_type="portfolio_summary", section="Portfolio",
            reporting_date=_ist_date(latest))
        sector_items = sorted(by_sector.items(), key=lambda pair: pair[1], reverse=True)[:12]
        sector_text = ", ".join(f"{key} {value:.2f}%" for key, value in sector_items)
        if sector_text:
            add("sector-allocation",
                f"{name} | Sector allocation as of {_ist_date(latest)}: {sector_text}.",
                "sector_allocation", record_type="portfolio_summary", section="Sector allocation",
                reporting_date=_ist_date(latest), value=sector_text)
        for item in holdings:
            company = _clean(item.get("company_name"))
            if not company:
                continue
            instrument = _clean(item.get("instrument_name"))
            sector = _clean(item.get("sector_name"))
            nature = _clean(item.get("nature_name"))
            rating = _clean(item.get("rating"))
            date = _ist_date(item.get("portfolio_date"))
            corpus = float(item.get("corpus_per") or 0)
            market_value = float(item.get("market_value") or 0)
            doc = f"{name} | Holding as of {date}: {company}"
            if instrument and instrument.lower() != company.lower():
                doc += f" ({instrument})"
            doc += f"; nature {nature}; sector {sector}"
            if rating:
                doc += f"; rating {rating}"
            doc += f"; {corpus:.2f}% of corpus"
            if market_value:
                doc += f"; market value {market_value:,.2f}"
            add("holding-" + digest([company, instrument, date])[:16], doc + ".", "holding",
                record_type="holding", company=company, sector=sector, nature=nature,
                rating=rating, reporting_date=date, corpus_per=corpus, market_value=market_value)

    for manager in data.get("fund_manager_details") or []:
        person = _clean(manager.get("person_name"))
        if not person:
            continue
        since = _ist_date(manager.get("date_from"))
        education = _clean(manager.get("education"))[:300]
        experience = _clean(manager.get("experience"))[:300]
        managed = len(manager.get("funds_managed") or [])
        doc = f"{name} | Fund manager {person}"
        if since:
            doc += f", managing this scheme since {since}"
        doc += "."
        if education:
            doc += f" Education: {education}."
        if experience:
            doc += f" Experience: {experience}."
        if managed:
            doc += f" Also manages {managed} other schemes as listed by Groww."
        add("manager-" + digest([person])[:12], doc, "fund_manager",
            record_type="fund_manager", manager=person, section="Fund management")

    monthly = {}
    for row in data.get("historic_fund_expense") or []:
        date = _date(row.get("as_on_date"))
        if not date:
            continue
        month = date[:7]
        prior = monthly.get(month)
        if not prior or date > _date(prior.get("as_on_date")):
            monthly[month] = row
    for month in sorted(monthly):
        row = monthly[month]
        date = _date(row.get("as_on_date"))
        total = row.get("expense_ratio")
        base = row.get("base_expense_ratio")
        if total is None:
            continue
        doc = f"{name} | Expense ratio history for {month} (as on {date}): total {float(total):.2f}% p.a."
        if base is not None:
            doc += f"; base {float(base):.2f}% p.a."
        add("expense-" + month, doc + ".", "expense_history",
            record_type="expense_history", reporting_date=date)

    for row in data.get("historic_exit_loads") or []:
        date = _date(row.get("as_on_date"))
        if not date:
            continue
        note = _clean(row.get("note")) or "no exit load recorded"
        doc = (f"{name} | Historical exit-load terms effective {date}: {note}; "
               f"front load {row.get('front_load', 0)}; back load {row.get('back_load', 0)}; "
               f"CDSC {'yes' if row.get('cdsc') else 'no'}.")
        add("exit-history-" + date, doc, "exit_load_history",
            record_type="exit_load_history", reporting_date=date)

    for text, answer in (faqs or {}).items():
        lowered = text.lower()
        for topic, needle in FAQ_MATCHES.items():
            if needle not in lowered:
                continue
            value = _clean(answer)
            if not value or re.search(r"\breturns?\b|\bcagr\b|\bperformance\b", value, re.I):
                break
            if len(value) > 700:
                value = value[:700].rsplit(" ", 1)[0].rstrip(".") + "…"
            add(FACT_RECORDS[topic][0], f"{name} | Groww FAQ — {text}: {value}", topic,
                record_type="faq", section="Groww FAQ", question=text, value=value)
            break

    if registry:
        for item in registry.get("sources", []):
            if item.get("role") in ("Groww listing", "Groww tracking variant"):
                continue
            if scheme["scope_name"] not in item.get("schemes", []):
                continue
            url = item.get("url")
            if not url:
                continue
            doc = f"{name} | Official source: {item.get('role', 'Source')} — {url}"
            if item.get("checked_on"):
                doc += f" (checked {item['checked_on']})"
            add("source-" + digest([url])[:12], doc + ".", "document",
                record_type="official_source", source_role=item.get("role", ""),
                ingestion_use=item.get("ingestion_use", ""), document_url=url)

    return rows


def extract(body, source, scheme, checked, registry=None):
    soup = BeautifulSoup(body, "html.parser")
    data = json.loads(soup.find(id="__NEXT_DATA__").string)["props"]["pageProps"]["mfServerSideData"]
    slug = source["url"].rsplit("/", 1)[1]
    codes = {v["amfi_code"] for v in scheme["variants"] if v["plan"] == "Direct Plan"
             and v["option"] in ("Growth", "Cumulative")}
    if (data["search_id"] != slug or data["plan_type"] != "Direct" or data["scheme_type"] != "Growth"
            or str(data["scheme_code"]) not in codes):
        raise ValueError(f"Unexpected scheme or plan on {slug}")
    faqs = {}
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            structured = json.loads(tag.string or "")
        except (TypeError, ValueError):
            continue
        if structured.get("@type") != "FAQPage":
            continue
        for item in structured.get("mainEntity", []):
            question = _clean(item.get("name"))
            answer = _clean((item.get("acceptedAnswer") or {}).get("text"))
            if question and answer:
                faqs[question] = answer
    nav_date = datetime.strptime(data["nav_date"], "%d-%b-%Y").date().isoformat()
    values = {
        "nav": (f"₹{data['nav']:,}", nav_date),
        "aum": (f"₹{data['aum']:,} crore", ""),
        "minimum_sip": (f"₹{data['min_sip_investment']:,}", ""),
        "minimum_lumpsum": (f"₹{data['min_investment_amount']:,}", ""),
        "category": (f"{data['category']} / {data['sub_category']}", ""),
        "primary_benchmark": (data["benchmark_name"], ""),
        "exit_load": (data["exit_load"], ""),
        "launch_date": (data["launch_date"], ""),
    }
    managers = [m["person_name"] for m in data["fund_manager_details"]
                if str(m["scheme_code"]) == str(data["scheme_code"]) and m.get("person_name")]
    if managers:
        values["fund_managers"] = (", ".join(dict.fromkeys(managers)), "")
    expense = max(data["historic_fund_expense"], key=lambda row: row["as_on_date"])
    if float(expense["expense_ratio"]) == float(data["expense_ratio"]):
        values["ter"] = (f"{float(data['expense_ratio']):.2f}%", expense["as_on_date"][:10])
    risk = soup.find(string=re.compile(r"^(?:Very High|High|Moderately High|Moderate|Low to Moderate|Low) Risk$", re.I))
    if risk:
        values["scheme_riskometer"] = (risk.strip(), "")
    lock = data.get("lock_in") or {}
    if scheme["id"] == "icici_elss" and lock.get("years") and not lock.get("months") and not lock.get("days"):
        values["elss_lock_in"] = (f"{lock['years']} years", "")
    holdings = data.get("holdings") or []
    if holdings and len({h["portfolio_date"] for h in holdings}) == 1:
        largest = sorted(holdings, key=lambda h: float(h["corpus_per"]), reverse=True)[:5]
        period = datetime.fromisoformat(largest[0]["portfolio_date"].replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Kolkata")).date()
        values["top_holdings"] = (", ".join(f"{h['company_name']} ({h['corpus_per']:.2f}%)" for h in largest), period.isoformat())
    records = {}
    for field, (value, period) in values.items():
        if not value or period > checked:
            raise ValueError(f"Invalid {field} for {slug}")
        meta = dict(scheme=scheme["id"], field=field, value=value, url=source["url"],
                    plan="Direct Plan", option="Growth", checked_on=checked, reporting_date=period)
        doc = f"{data['scheme_name']} | {LABELS[field][0]}: {value}"
        records[f"{scheme['id']}-{field}"] = (doc, meta)
    records.update(_extra_records(data, source, scheme, checked, registry, faqs))
    return records


def refresh_listings(database, public, chroma):
    registry = read_registry()
    catalogue = json.loads((ROOT / "reports/catalogue.json").read_text())
    schemes = {s["scope_name"]: s for s in catalogue["schemes"]}
    rows = {}
    seen = set()
    checked = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    for source in registry["sources"]:
        if source["role"] != "Groww listing":
            continue
        name, = source["schemes"]
        if name in seen:
            raise ValueError("Duplicate canonical Groww listing")
        seen.add(name)
        rows.update(extract(fetch(public, source["url"], {source["url"]}), source,
                            schemes[name], checked, registry))
    if seen != schemes.keys():
        raise ValueError("Incomplete Groww scheme coverage")
    for source in registry["sources"]:
        ref = source.get("reviewed_reference")
        if ref:
            key = "reference-" + digest([source["url"], ref])
            rows[key] = (ref["en"] + "\n" + ref["hi"], {"url":source["url"], "field":ref["field"]})
    fingerprint = digest([EMBEDDING_REVISION, rows])
    with closing(connect(database)) as db:
        current = db.execute("SELECT collection, fingerprint FROM groww_index WHERE singleton=1").fetchone()
        if current and current[1] == fingerprint and chroma.get(ROUTE+"/"+current[0]).is_success:
            return current[0], len(rows)
        encoder = LocalE5(Path(os.getenv("E5_MODEL_DIR", ROOT/".runtime/e5"/EMBEDDING_REVISION)))
        entries = [(key, doc, meta, encoder.encode("passage: " + doc))
                   for key, (doc, meta) in rows.items()]
        name = "groww-listings-"+uuid.uuid4().hex
        cid = chroma.post(ROUTE,json={"name":name}).raise_for_status().json()["id"]
        path = ROUTE+"/"+cid
        try:
            for start in range(0, len(entries), 64):
                batch = entries[start:start + 64]
                chroma.post(path+"/add", json={
                    "ids": [entry[0] for entry in batch],
                    "documents": [entry[1] for entry in batch],
                    "metadatas": [entry[2] for entry in batch],
                    "embeddings": [entry[3] for entry in batch],
                }).raise_for_status()
            total = chroma.get(path+"/count").raise_for_status().json()
            actual, offset = {}, 0
            while offset < total:
                batch = chroma.post(path+"/get", json={
                    "include": ["documents", "metadatas"], "limit": 256, "offset": offset,
                }).raise_for_status().json()
                if not batch["ids"]:
                    break
                actual.update(zip(batch["ids"], zip(batch["documents"], batch["metadatas"])))
                offset += len(batch["ids"])
            if actual != rows:
                raise ValueError("Groww collection readback failed")
            with db:
                db.execute("INSERT OR REPLACE INTO groww_index VALUES(1,?,?)",(name,fingerprint))
        except Exception:
            chroma.delete(ROUTE + "/" + cid)
            raise
    return name, len(rows)


if __name__ == "__main__":
    from app.ingest.refresh import writer
    db = Path(os.getenv("SQLITE_PATH", ROOT/".runtime/catalogue.db"))
    initialize(db,json.loads((ROOT/"reports/catalogue.json").read_text()))
    with writer(db), httpx.Client(timeout=30) as public, httpx.Client(
            base_url=os.getenv("CHROMA_URL","http://127.0.0.1:18000"),timeout=30) as chroma:
        print(*refresh_listings(db,public,chroma))
