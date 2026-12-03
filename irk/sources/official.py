"""Primary numbers from US government statistics and SEC institutional filings.

Government series are read from each agency's own endpoint, so the number is the one the
agency publishes, not a re-host:
  - FRED (St. Louis Fed; carries BLS, BEA, Census, Fed series): fredapi with IRK_FRED_API_KEY,
    otherwise the keyless fredgraph.csv download. With a key, the first-release value is also
    fetched, so a claim that quotes a since-revised number is caught.
  - BLS: API v2 with IRK_BLS_API_KEY, otherwise keyless API v1 (25 queries/day).
  - EIA: API v2 `seriesid` endpoint; needs IRK_EIA_API_KEY.
13F holdings (big investors' quarterly positions) come from SEC filings via OpenBB.

Every lookup returns the same shape as sec.primary_value, so verify.judge treats them alike:
{"value", "source", "latest_end", "latest_value", "latest_source"}.
"""
from __future__ import annotations

import io
import os
from datetime import date

import pandas as pd
import requests_cache
from tenacity import retry, stop_after_attempt, wait_exponential

_session = requests_cache.CachedSession(".cache/official", expire_after=86400)
_session.headers["User-Agent"] = "industry-research-kit/0.2 (+research tool)"


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
def _get(url: str, **kw):
    r = _session.get(url, timeout=30, **kw)
    r.raise_for_status()
    return r


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
def _post(url: str, json: dict):
    r = _session.post(url, json=json, timeout=30)
    r.raise_for_status()
    return r


# ---------- pure logic (tested offline) ----------
def series_lookup(obs: list[tuple[date, float]], obs_date: date, scale: float = 1.0,
                  label: str = "") -> dict:
    """Value at `obs_date` and the most recent observation, scaled into the claim's unit."""
    obs = sorted((d, v) for d, v in obs if v is not None and not pd.isna(v))
    if not obs:
        return {"value": None, "source": f"{label}: no observations", "latest_end": None,
                "latest_value": None, "latest_source": ""}
    hit = [v for d, v in obs if d == obs_date]
    l_end, l_val = obs[-1]
    return {"value": hit[0] * scale if hit else None,
            "source": f"{label} observation {obs_date}" if hit else f"{label}: no observation for {obs_date}",
            "latest_end": l_end, "latest_value": l_val * scale, "latest_source": f"{label} observation {l_end}"}


def bls_rows_to_obs(rows: list[dict]) -> list[tuple[date, float]]:
    """BLS API rows ({"year": "2026", "period": "M10", "value": "159,123"}) -> monthly/quarterly/annual dates."""
    out = []
    for r in rows:
        p, y = r["period"], int(r["year"])
        try:
            v = float(str(r["value"]).replace(",", ""))
        except ValueError:  # "-" = not available
            continue
        if p.startswith("M") and p != "M13":
            out.append((date(y, int(p[1:]), 1), v))
        elif p.startswith("Q"):
            out.append((date(y, 3 * int(p[1:]) - 2, 1), v))
        elif p in ("A01", "M13"):
            out.append((date(y, 1, 1), v))
    return sorted(out)


def holdings_total(df: pd.DataFrame, cusip: str, field: str) -> float | None:
    """A 13F lists one row per (security, discretion, manager); the position is their sum."""
    col = {"value": "value", "shares": "principal_amount"}[field]
    d = df[df["cusip"].astype(str).str.upper() == cusip.upper()]
    return float(d[col].sum()) if len(d) else None


# ---------- fetchers ----------
def fred_obs(series_id: str) -> tuple[list[tuple[date, float]], str, list[tuple[date, float]] | None]:
    key = os.environ.get("IRK_FRED_API_KEY")
    if key:
        from fredapi import Fred
        fred = Fred(api_key=key)
        s = fred.get_series(series_id)
        try:
            first = fred.get_series_first_release(series_id)
            first_obs = [(d.date(), float(v)) for d, v in first.items()]
        except ValueError:  # daily series exceed FRED's 2,000-vintage limit; market rates are not revised
            first_obs = None
        return ([(d.date(), float(v)) for d, v in s.items()], f"FRED {series_id} (API)", first_obs)
    text = _get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}").text
    df = pd.read_csv(io.StringIO(text))
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")  # "." marks missing
    return ([(date.fromisoformat(str(d)[:10]), v) for d, v in zip(df.iloc[:, 0], df[series_id])],
            f"FRED {series_id} (fredgraph.csv)", None)


def bls_obs(series_id: str, start_year: int, end_year: int) -> tuple[list[tuple[date, float]], str]:
    key = os.environ.get("IRK_BLS_API_KEY")
    body = {"seriesid": [series_id], "startyear": str(start_year), "endyear": str(end_year)}
    if key:
        body["registrationkey"] = key
        url, ver = "https://api.bls.gov/publicAPI/v2/timeseries/data/", "v2"
    else:
        url, ver = "https://api.bls.gov/publicAPI/v1/timeseries/data/", "v1"
    j = _post(url, body).json()
    if j.get("status") != "REQUEST_SUCCEEDED":
        raise RuntimeError(f"BLS {ver}: {j.get('message')}")
    return bls_rows_to_obs(j["Results"]["series"][0]["data"]), f"BLS {series_id} (API {ver})"


def eia_value(row: dict) -> float | None:
    """EIA v2 names the data field after the measure ('sales', 'price', 'generation'), not 'value'."""
    if row.get("value") is not None:
        return float(row["value"])
    for k, v in row.items():
        if k == "period" or k.endswith("-units") or k.endswith("id") or isinstance(v, bool):
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


def eia_obs(series_id: str) -> tuple[list[tuple[date, float]], str]:
    key = os.environ.get("IRK_EIA_API_KEY")
    if not key:
        raise RuntimeError("EIA needs IRK_EIA_API_KEY (free: https://www.eia.gov/opendata/register.php)")
    j = _get(f"https://api.eia.gov/v2/seriesid/{series_id}", params={"api_key": key}).json()
    out = []
    for r in j["response"]["data"]:
        p = str(r["period"])
        d = date(int(p[:4]), int(p[5:7]) if len(p) >= 7 else 1, int(p[8:10]) if len(p) >= 10 else 1)
        v = eia_value(r)
        if v is not None:
            out.append((d, v))
    return sorted(out), f"EIA {series_id} (API v2)"  # API returns newest first


def series_value(provider: str, series_id: str, obs_date: date, scale: float = 1.0) -> dict:
    first = None
    if provider == "fred":
        obs, label, first = fred_obs(series_id)
    elif provider == "bls":
        obs, label = bls_obs(series_id, obs_date.year - 1, date.today().year)
    elif provider == "eia":
        obs, label = eia_obs(series_id)
    elif provider == "census":
        from .census import construction_series
        obs, label, _ = construction_series(series_id)
    else:
        raise ValueError(f"unknown provider {provider}")
    res = series_lookup(obs, obs_date, scale, label)
    if first:
        fr = [v for d, v in first if d == obs_date]
        if fr and res["value"] is not None and abs(fr[0] * scale - res["value"]) > 1e-9:
            res["first_release"] = fr[0] * scale
            res["source"] += f"; first release was {fr[0] * scale:,.0f}, now {res['value']:,.0f} (revised since)"
    return res


def form13f_value(holder_cik: str, cusip: str, period_end: date, field: str = "value") -> dict:
    from openbb import obb
    df = obb.sec.form_13f(symbol=holder_cik, date=period_end, provider="sec").to_dataframe()
    v = holdings_total(df, cusip, field)
    label = f"SEC 13F-HR CIK {holder_cik} period {period_end}"
    latest = obb.sec.form_13f(symbol=holder_cik, provider="sec").to_dataframe()
    l_end = pd.to_datetime(latest["period_ending"]).max().date() if len(latest) else None
    l_val = holdings_total(latest, cusip, field) if len(latest) else None
    return {"value": v, "source": label if v is not None else f"{label}: CUSIP {cusip} not held",
            "latest_end": l_end, "latest_value": l_val,
            "latest_source": f"SEC 13F-HR CIK {holder_cik} period {l_end}"}
