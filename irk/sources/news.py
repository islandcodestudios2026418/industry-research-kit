"""Official company news: SEC 8-K / 6-K filings and their press-release exhibits (EX-99).

A press release furnished to the SEC is the company's own text with a filing date and an
accession number, so it is citable as tier A, unlike a repost or a news summary.
8-K item codes say what kind of event it is (2.02 results, 1.01 material agreement, ...).
"""
from __future__ import annotations

from datetime import date, timedelta

from edgar import Company

from . import sec as _sec  # noqa: F401  sets the generic SEC identity

ITEMS = {"1.01": "material agreement", "1.02": "agreement terminated", "2.01": "acquisition/disposal",
         "2.02": "results of operations", "2.03": "new debt obligation", "3.02": "unregistered equity sale",
         "5.02": "officer/director change", "5.07": "shareholder vote", "7.01": "Reg FD disclosure",
         "8.01": "other events", "9.01": "exhibits"}


def recent_filings(ticker: str, days: int = 30, form: str = "8-K") -> list[dict]:
    since = date.today() - timedelta(days=days)
    out = []
    for f in Company(ticker).get_filings(form=form).head(40):
        if f.filing_date < since:
            break
        items = [i.strip() for i in str(getattr(f, "items", "") or "").split(",") if i.strip()]
        out.append({"ticker": ticker, "form": f.form, "filed": str(f.filing_date), "accession": f.accession_no,
                    "items": [f"{i} {ITEMS.get(i, '')}".strip() for i in items],
                    "exhibits": [a.document for a in f.attachments
                                 if str(a.document_type).upper().startswith("EX-99")],
                    "url": f.homepage_url})
    return out


def exhibit_text(ticker: str, accession: str, max_chars: int = 20000) -> dict:
    """Text of the EX-99 exhibits (press releases) of one filing."""
    for form in ("8-K", "6-K"):
        for f in Company(ticker).get_filings(form=form).head(80):
            if f.accession_no != accession:
                continue
            parts = []
            for a in f.attachments:
                if str(a.document_type).upper().startswith("EX-99"):
                    try:
                        parts.append(f"## {a.document}\n{a.text() or ''}")
                    except Exception as e:
                        parts.append(f"## {a.document}\n(could not read: {e})")
            text = "\n\n".join(parts)
            return {"source": f"SEC {f.form} {accession} filed {f.filing_date}", "url": f.homepage_url,
                    "text": text[:max_chars], "truncated": len(text) > max_chars}
    return {"source": None, "text": "", "error": f"{accession} not found among recent 8-K/6-K of {ticker}"}
