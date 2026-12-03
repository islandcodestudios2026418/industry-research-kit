"""Data model for claims, evidence and verdicts (Pydantic v2)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field


class Tier(str, Enum):
    A = "A"  # primary: regulator filing, company IR, government release
    B = "B"  # established media / research firm quoting primary data
    C = "C"  # blogs, vendor marketing, directories, unattributed


class Status(str, Enum):
    VERIFIED = "VERIFIED"            # primary source matches the claim
    CORRECTED = "CORRECTED"          # primary source contradicts the claim
    OUTDATED = "OUTDATED"            # claim matches an old period; primary has newer data
    CORROBORATED = "CORROBORATED"    # >=2 independent secondary sources agree, no primary
    CONTESTED = "CONTESTED"          # sources disagree beyond tolerance, nothing settles it
    SINGLE_SOURCE = "SINGLE_SOURCE"  # only one source supports it
    MISQUOTED = "MISQUOTED"          # the cited page does not contain the number
    UNVERIFIABLE = "UNVERIFIABLE"    # no usable evidence


class PrimarySpec(BaseModel):
    """How to fetch the authoritative number."""
    kind: Literal["sec_xbrl", "sec_text", "series", "sec_13f"]
    ticker: str = ""                  # sec_*: company ticker; sec_13f: the holder's CIK
    concept: Optional[str] = None     # sec_xbrl, e.g. us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax
    period_end: Optional[date] = None # sec_xbrl: end of the period the claim is about
    filed_from: Optional[date] = None # sec_text: filing-date window to search
    filed_to: Optional[date] = None
    measure: Literal["quarter", "instant", "ytd", "year"] = "quarter"
    form: str = "10-Q"
    cumulative: bool = False          # cash-flow items are reported year-to-date
    # series: official government time series
    provider: Optional[Literal["fred", "bls", "eia", "census"]] = None
    series_id: Optional[str] = None   # e.g. PAYEMS (FRED), CES0000000001 (BLS), ELEC.SALES.US-ALL.M (EIA)
    obs_date: Optional[date] = None   # observation date (monthly series: first of the month)
    scale: float = 1.0                # series unit -> claim unit, e.g. 1000 for "thousands of persons"
    # sec_13f: one holder's position in one security
    cusip: Optional[str] = None
    field: Literal["value", "shares"] = "value"


class Claim(BaseModel):
    id: str
    statement: str
    entity: str
    value: Optional[float] = None     # in `unit`
    unit: str = "USD"
    period: Optional[str] = None      # human label, e.g. "2026 Q2"
    tolerance_pct: float = 2.0
    cited: list[str] = Field(default_factory=list)       # URLs the original text relied on
    keywords: list[str] = Field(default_factory=list)    # words that must appear near the number
    entity_domains: list[str] = Field(default_factory=list)  # company domains => Tier A
    primary: Optional[PrimarySpec] = None
    derived_from: list[str] = Field(default_factory=list)    # ratio claims built from other claims
    formula: Optional[str] = None                             # e.g. "capex_q2 / revenue_q2"
    conflicting: list[dict] = Field(default_factory=list)    # [{"value": 6e9, "url": "..."}] rival figures


class Evidence(BaseModel):
    claim_id: str
    source: str                       # URL or "sec:CRWV:0001769628-26-000366"
    domain: str
    tier: Tier
    value: Optional[float] = None
    period_label: Optional[str] = None
    found_in_text: Optional[bool] = None
    snippet: Optional[str] = None
    note: Optional[str] = None
    retrieved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Verdict(BaseModel):
    claim_id: str
    status: Status
    claimed: Optional[float]
    best_value: Optional[float]
    best_source: Optional[str]
    newer_value: Optional[float] = None
    newer_period: Optional[str] = None
    reasons: list[str] = Field(default_factory=list)
