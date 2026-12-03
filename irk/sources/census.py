"""US Census Bureau: construction spending (incl. data centers) and imports by product and country.

- Construction: the Bureau's own spreadsheet of private construction, seasonally adjusted annual
  rate, which has a separate "Data center" column (the API only has the broad "Office" category).
  Keyless. Values are millions of dollars; a "p" suffix marks preliminary, "r" revised.
- Imports: International Trade API, monthly general imports by HS code and country. Needs
  IRK_CENSUS_API_KEY. HS 847150 = processing units (servers), 847330 = parts of computers,
  854231 = processors and controllers (GPUs/CPUs).
"""
from __future__ import annotations

import io
import os
from datetime import date, datetime

import pandas as pd

from .official import _get

PRIVATE_SA = "https://www.census.gov/construction/c30/xlsx/privsatime.xlsx"


def parse_month(label: str) -> tuple[date, str]:
    """'Oct-26p' -> (2026-10-01, 'preliminary')."""
    s = str(label).strip()
    status = {"p": "preliminary", "r": "revised"}.get(s[-1:], "final")
    s = s.rstrip("pr")
    return datetime.strptime(s, "%b-%y").date().replace(day=1), status


def construction_series(column: str = "Data center") -> tuple[list[tuple[date, float]], str, dict]:
    raw = pd.read_excel(io.BytesIO(_get(PRIVATE_SA).content), header=None)
    hdr = next(i for i, r in raw.iterrows() if str(r.iloc[0]).strip() == "Date")
    cols = [str(c).split("\n")[0].replace("_x000D_", "").strip() for c in raw.iloc[hdr]]
    if column not in cols:
        raise KeyError(f"{column!r} not in Census table; columns: {cols[:20]}")
    j = cols.index(column)
    obs, status = [], {}
    for _, r in raw.iloc[hdr + 1:].iterrows():
        try:
            d, st = parse_month(r.iloc[0])
            v = float(r.iloc[j])
        except (ValueError, TypeError):
            continue
        obs.append((d, v * 1e6))
        if st != "final":
            status[str(d)] = st
    return sorted(obs), f"Census private construction, SAAR, column '{column}' ({PRIVATE_SA})", status


def is_country(code: str) -> bool:
    """Trade API rows include groupings (APEC, OECD, '1XXX' North America); countries are 4 digits not starting 0."""
    return len(code) == 4 and code.isdigit() and not code.startswith("0")


def imports_by_country(hs: str, month: str, top: int = 10) -> dict:
    key = os.environ.get("IRK_CENSUS_API_KEY")
    if not key:
        raise RuntimeError("Census trade API needs IRK_CENSUS_API_KEY")
    lvl = f"HS{len(hs)}"
    j = _get("https://api.census.gov/data/timeseries/intltrade/imports/hs",
             params={"get": "CTY_CODE,CTY_NAME,GEN_VAL_MO,I_COMMODITY_SDESC", "I_COMMODITY": hs,
                     "time": month, "COMM_LVL": lvl, "key": key}).json()
    hdr, rows = j[0], j[1:]
    ix = {h: hdr.index(h) for h in ("CTY_CODE", "CTY_NAME", "GEN_VAL_MO", "I_COMMODITY_SDESC")}
    total = next((float(r[ix["GEN_VAL_MO"]]) for r in rows if r[ix["CTY_CODE"]] == "-"), None)
    countries = sorted(({"country": r[ix["CTY_NAME"]].title(), "value_usd": float(r[ix["GEN_VAL_MO"]])}
                        for r in rows if is_country(r[ix["CTY_CODE"]])), key=lambda x: -x["value_usd"])
    for c in countries:
        c["share_pct"] = round(c["value_usd"] / total * 100, 1) if total else None
    return {"hs": hs, "description": rows[0][ix["I_COMMODITY_SDESC"]] if rows else None, "month": month,
            "total_usd": total, "countries": countries[:top],
            "source": "Census International Trade API, general imports (GEN_VAL_MO)"}
