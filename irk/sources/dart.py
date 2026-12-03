"""Korean listed companies' filings via OpenDART (Financial Supervisory Service). Needs IRK_DART_API_KEY.

Key accounts (revenue, operating income, net income, assets) from periodic reports, consolidated.
Report codes: 11013 Q1, 11012 half year, 11014 Q3, 11011 annual. For income-statement items in a
quarterly report, thstrm_amount is the quarter and thstrm_add_amount the year to date.
"""
from __future__ import annotations

import os

from .official import _get

CORP = {"SK hynix": "00164779", "000660": "00164779",
        "Samsung Electronics": "00126380", "005930": "00126380"}
REPORTS = {"Q1": "11013", "H1": "11012", "Q3": "11014", "FY": "11011"}
ACCOUNTS = {"매출액": "revenue", "영업이익": "operating_income", "당기순이익": "net_income",
            "자산총계": "total_assets", "부채총계": "total_liabilities", "자본총계": "total_equity"}


def _num(s: str | None) -> float | None:
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def key_accounts(company: str, year: int, report: str = "Q3") -> dict:
    key = os.environ.get("IRK_DART_API_KEY")
    if not key:
        raise RuntimeError("OpenDART needs IRK_DART_API_KEY")
    corp = CORP.get(company, company)
    j = _get("https://opendart.fss.or.kr/api/fnlttSinglAcnt.json",
             params={"crtfc_key": key, "corp_code": corp, "bsns_year": str(year),
                     "reprt_code": REPORTS[report]}).json()
    if j.get("status") != "000":
        return {"error": f"OpenDART {j.get('status')}: {j.get('message')}", "company": company}
    out = {}
    for r in j["list"]:
        if r.get("fs_div") != "CFS" or r.get("account_nm") not in ACCOUNTS:
            continue
        name = ACCOUNTS[r["account_nm"]]
        out[name] = {"period": _num(r.get("thstrm_amount")), "year_to_date": _num(r.get("thstrm_add_amount")),
                     "prior_year_period": _num(r.get("frmtrm_amount")), "label": r.get("thstrm_nm"),
                     "currency": r.get("currency", "KRW")}
    return {"company": company, "corp_code": corp, "year": year, "report": report,
            "accounts": out, "rcept_no": j["list"][0].get("rcept_no") if j["list"] else None,
            "source": f"OpenDART fnlttSinglAcnt {corp} {year} {report} (consolidated)"}
