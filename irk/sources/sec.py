"""Primary numbers from SEC XBRL filings (edgartools).

Pitfall handled here: cash-flow concepts (e.g. capex) are reported year-to-date in 10-Qs.
A single quarter must be derived as YTD(this quarter) - YTD(previous quarter); quoting the
YTD figure as "quarterly capex" is a common error in secondary write-ups.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date

import pandas as pd
from edgar import Company, set_identity
from tenacity import retry, stop_after_attempt, wait_exponential

# SEC asks automated clients to identify themselves. Use a generic identity; never a personal email.
set_identity(os.environ.get("IRK_SEC_IDENTITY", "industry-research-kit research-bot@example.com"))


@dataclass
class Fact:
    value: float
    start: date | None
    end: date
    accession: str
    form: str
    filed: date


def _facts(ticker: str, concept: str, forms: tuple[str, ...], limit: int = 6) -> list[Fact]:
    out: list[Fact] = []
    company = Company(ticker)
    for form in forms:
        for filing in list(company.get_filings(form=form))[:limit]:
            df = filing.xbrl().facts.to_dataframe()
            d = df[(df["concept"] == concept) & (~df["is_dimensioned"].astype(bool))]
            for _, r in d.iterrows():
                end = r["period_end"] if pd.notna(r.get("period_end")) else r.get("period_instant")
                if pd.isna(end):
                    continue
                start = r["period_start"] if pd.notna(r.get("period_start")) else None
                out.append(Fact(float(r["numeric_value"]),
                                date.fromisoformat(str(start)[:10]) if start else None,
                                date.fromisoformat(str(end)[:10]),
                                filing.accession_no, filing.form, filing.filing_date))
    return out


def _months(f: Fact) -> int:
    if f.start is None:
        return 0
    return round((f.end - f.start).days / 30.4)


def quarter_value(facts: list[Fact], period_end: date, cumulative: bool) -> tuple[float | None, str]:
    """Value for the 3-month period ending `period_end`.

    A 3-month fact is used as is. Otherwise the quarter is YTD(this quarter) - YTD(previous
    quarter), and only from a pair with the same start that differs by exactly 3 months.
    That rule rejects trailing-twelve-month figures (Amazon reports TTM cash flows), which
    would otherwise be mistaken for a year-to-date total."""
    direct = [f for f in facts if f.end == period_end and _months(f) == 3]
    if direct:
        f = direct[0]
        return f.value, f"{f.form} {f.accession} (3 months to {f.end})"
    for cur in sorted((f for f in facts if f.end == period_end and _months(f) > 3), key=_months):
        prev = [f for f in facts if f.start == cur.start and f.end < cur.end and _months(cur) - _months(f) == 3]
        if prev:
            pv = prev[0]
            return cur.value - pv.value, (f"derived: YTD to {cur.end} ({cur.value:,.0f}, {cur.accession}) "
                                          f"- YTD to {pv.end} ({pv.value:,.0f}, {pv.accession})")
    return None, "no 3-month fact and no YTD pair 3 months apart"


def latest(facts: list[Fact], measure: str, cumulative: bool) -> tuple[date | None, float | None, str]:
    """Most recent period available, for OUTDATED detection."""
    if not facts:
        return None, None, ""
    if measure == "instant":
        f = max(facts, key=lambda f: f.end)
        return f.end, f.value, f"{f.form} {f.accession}"
    end = max(f.end for f in facts)
    v, src = quarter_value(facts, end, cumulative)
    return end, v, src


def primary_value(ticker: str, concept: str, period_end: date, measure: str,
                  cumulative: bool, form: str) -> dict:
    forms = (form,) if form != "10-Q" else ("10-Q", "10-K")
    facts = _facts(ticker, concept, forms)
    if measure == "instant":
        hit = [f for f in facts if f.end == period_end]
        value, src = (hit[0].value, f"{hit[0].form} {hit[0].accession}") if hit else (None, "no fact")
    elif measure == "year":
        hit = [f for f in facts if f.end == period_end and _months(f) == 12]
        value, src = (hit[0].value, f"{hit[0].form} {hit[0].accession}") if hit else (None, "no fact")
    else:
        value, src = quarter_value(facts, period_end, cumulative)
    l_end, l_val, l_src = latest(facts, measure, cumulative)
    return {"value": value, "source": src, "latest_end": l_end, "latest_value": l_val, "latest_source": l_src}


def filing_text_evidence(ticker: str, form: str, filed_from: date, filed_to: date,
                         value: float, keywords: list[str], tolerance_pct: float, unit: str = "USD") -> dict:
    """For filers without XBRL financials (e.g. 6-K press releases): search exhibit text."""
    from ..numbers import find_value_near
    company = Company(ticker)
    checked = []
    for filing in company.get_filings(form=form):
        if not (filed_from <= filing.filing_date <= filed_to):
            continue
        for att in filing.attachments:
            if not str(getattr(att, "document_type", "")).upper().startswith(("EX-99", "6-K", "10-")):
                continue
            try:
                text = att.text() or ""
            except Exception:
                continue
            checked.append(f"{filing.accession_no}/{att.document}")
            ok, snip = find_value_near(text, value, keywords, tolerance_pct, unit=unit)
            if ok:
                return {"found": True, "source": f"SEC {form} {filing.accession_no} {att.document} "
                                                  f"(filed {filing.filing_date})", "snippet": snip}
    return {"found": False, "source": f"searched {len(checked)} exhibits", "snippet": None}


@retry(stop=stop_after_attempt(4), wait=wait_exponential(min=2, max=20), reraise=True)
def _company_facts(ticker: str) -> pd.DataFrame:
    return Company(ticker).get_facts().to_pandas()


def quarterly_series(ticker: str, concept: str, cumulative: bool = False) -> tuple[list[tuple[date, float]], str]:
    """Every 3-month value of one XBRL concept from SEC companyfacts (one request per company).

    Cash-flow concepts are year-to-date in 10-Qs; with cumulative=True each quarter is derived
    as YTD minus the previous YTD, the same rule as quarter_value()."""
    df = _company_facts(ticker)
    d = df[(df["concept"] == concept) & (df["period_type"] == "duration")].dropna(subset=["period_end"])
    # the same period recurs in later filings as a comparative; a restated value supersedes the old one
    order = {"Q1": 1, "Q2": 2, "Q3": 3, "Q4": 4, "FY": 4}  # "FY" sorts before "Q1" as text
    filed = [int(y) * 10 + order.get(str(q), 0) if pd.notna(y) else 0
             for y, q in zip(d["fiscal_year"], d["fiscal_period"])]
    d = d.assign(_filed=filed).sort_values("_filed", kind="stable") \
         .drop_duplicates(subset=["period_start", "period_end"], keep="last")
    facts = [Fact(float(r.numeric_value),
                  date.fromisoformat(str(r.period_start)[:10]) if pd.notna(r.period_start) else None,
                  date.fromisoformat(str(r.period_end)[:10]), "companyfacts", "XBRL", date.today())
             for r in d.itertuples()]
    ends = sorted({f.end for f in facts if _months(f) in (3, 6, 9, 12)})
    out = []
    for end in ends:
        v, _ = quarter_value(facts, end, cumulative)
        if v is not None:
            out.append((end, v))
    return out, f"SEC XBRL {ticker} {concept} (companyfacts)"
