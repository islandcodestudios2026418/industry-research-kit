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
    """Value for the 3-month period ending `period_end`."""
    direct = [f for f in facts if f.end == period_end and _months(f) == 3]
    if direct and not cumulative:
        f = direct[0]
        return f.value, f"{f.form} {f.accession} (3 months to {f.end})"
    ytd = [f for f in facts if f.end == period_end and _months(f) > 3]
    if not ytd:
        if direct:
            return direct[0].value, f"{direct[0].form} {direct[0].accession}"
        return None, "no fact for period"
    cur = max(ytd, key=_months)
    if _months(cur) == 3:
        return cur.value, f"{cur.form} {cur.accession}"
    prev_end_candidates = [f for f in facts if f.start == cur.start and f.end < cur.end]
    if not prev_end_candidates:
        if _months(cur) <= 3:
            return cur.value, f"{cur.form} {cur.accession}"
        return None, f"YTD {cur.value:,.0f} found but no earlier YTD to subtract"
    prev = max(prev_end_candidates, key=lambda f: f.end)
    return cur.value - prev.value, (f"derived: YTD to {cur.end} ({cur.value:,.0f}, {cur.accession}) "
                                    f"- YTD to {prev.end} ({prev.value:,.0f}, {prev.accession})")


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
