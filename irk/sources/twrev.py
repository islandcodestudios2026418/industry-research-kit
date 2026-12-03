"""Taiwan listed companies' monthly revenue (FinMind open data API, github.com/FinMind/FinMind).

Monthly revenue is filed with TWSE/TPEx by the 10th of the following month, so it is the
fastest official read on the Taiwan server, chip and component supply chain.
Keyless use is rate-limited; set IRK_FINMIND_TOKEN for higher limits.
FinMind's `date` column is the release month; the revenue month is revenue_year/revenue_month.
"""
from __future__ import annotations

import os
from datetime import date

from .official import _get

API = "https://api.finmindtrade.com/api/v4/data"


def rows_to_obs(rows: list[dict]) -> list[tuple[date, float]]:
    return sorted((date(int(r["revenue_year"]), int(r["revenue_month"]), 1), float(r["revenue"])) for r in rows)


def monthly_revenue(stock_id: str, start: date) -> tuple[list[tuple[date, float]], str]:
    params = {"dataset": "TaiwanStockMonthRevenue", "data_id": stock_id, "start_date": start.isoformat()}
    headers = {}
    if tok := os.environ.get("IRK_FINMIND_TOKEN"):
        headers["Authorization"] = f"Bearer {tok}"
    j = _get(API, params=params, headers=headers).json()
    if j.get("status") != 200:
        raise RuntimeError(f"FinMind: {j.get('msg')}")
    return rows_to_obs(j["data"]), f"TWSE/TPEx monthly revenue {stock_id} (FinMind)"
