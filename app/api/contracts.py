from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

Language = Literal["en", "hi"]
SchemeId = Literal["icici_elss", "icici_liquid", "icici_balanced_advantage", "icici_nifty_50_index"]
FactTopic = Literal["groww_rating", "sector_allocation", "stamp_duty", "portfolio_turnover",
                    "base_expense_ratio", "fund_house", "registrar", "investment_objective",
                    "minimum_additional_investment", "minimum_withdrawal", "sip_allowed",
                    "lumpsum_allowed", "stp", "swp", "nfo", "documents",
                    "how_to_invest", "how_to_redeem", "sip_and_lumpsum", "pe_pb_ratio"]
Intent = Literal["ter", "exit_load", "minimum_sip", "elss_lock_in", "scheme_riskometer",
                 "primary_benchmark", "nav", "aum", "category", "fund_managers", "launch_date", "minimum_lumpsum", "top_holdings", "statement", "advice", "performance",
                 "account_safety", "mutual_fund_education", "groww_fact"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Ask(Contract):
    language: Language
    intent: Intent
    scheme_id: SchemeId | None = None
    fact_topic: FactTopic | None = None
    plan: Literal["Direct Plan", "Regular Plan"] | None = None
    option: Literal["Growth", "Cumulative", "IDCW", "IDCW Others", "Daily IDCW", "Weekly IDCW", "Monthly IDCW"] | None = None
    frequency: Literal["daily", "weekly", "monthly", "quarterly"] | None = None
    channel: Literal["amc", "groww", "consolidated"] | None = None
    document_type: Literal["account", "realised_capital_gains", "elss_tax"] | None = None
    reporting_period: str | None = Field(default=None, pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$", max_length=7)

    @model_validator(mode="after")
    def check_applicability(self):
        allowed = {"language", "intent", "scheme_id"}
        if self.intent not in ("statement", "advice", "performance",
                               "account_safety", "mutual_fund_education"):
            allowed.update(("plan", "option", "channel", "reporting_period"))
        if self.intent == "minimum_sip":
            allowed.add("frequency")
        if self.intent == "statement":
            allowed.update(("document_type", "channel"))
        if self.intent == "groww_fact":
            if self.fact_topic is None:
                raise ValueError("Missing fact topic")
            allowed.add("fact_topic")
        elif self.fact_topic is not None:
            raise ValueError("Invalid fact topic")
        if self.model_fields_set - allowed or (self.plan or self.option) and not self.scheme_id:
            raise ValueError("Invalid field combination")
        if self.channel == "consolidated" and self.intent != "statement":
            raise ValueError("Invalid channel")
        return self


class Source(Contract):
    title: str
    url: HttpUrl


class SourceDate(Contract):
    as_of: str | None = None
    last_verified_on: date


class Choice(Contract):
    id: SchemeId
    label: str


class Reply(Contract):
    status: Literal["fact", "evidence_found", "clarification", "insufficient_evidence", "refusal"]
    language: Language
    sentences: list[str] = Field(min_length=1, max_length=3)
    source: Source
    source_date: SourceDate
    choices: list[Choice] | None = None
