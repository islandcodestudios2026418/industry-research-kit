"""Issachar research tools as an MCP server (stdio).

    .venv/Scripts/python -m irk.mcp_server

Tools are read-only. Official accounts come from registry/official_accounts.yaml, where a handle
counts as official only if its X profile links to the organization's own domain (checked live).
X posts are leads; filings and agency data are evidence. Every result carries its source.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml
from mcp.server.mcpserver import MCPServer

from .config import load_keys

load_keys()  # MCP clients may start the server with a minimal environment
ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "registry" / "official_accounts.yaml"

server = MCPServer(
    name="issachar-research",
    instructions=(
        "Industry research tools for the AI compute supply chain. Primary sources settle numbers: "
        "SEC filings, agency series, company press releases filed with the SEC. X posts, including "
        "official accounts, are leads to be checked against a filing or release, never evidence by "
        "themselves. Quote the source returned with each result."),
)


def _x_cache(key: str, items: list[dict]) -> tuple[list[dict], dict]:
    """X is the least stable channel. Save every successful result; when a call fails, return the
    last saved result marked stale, with when it was fetched, instead of nothing."""
    path = ROOT / "data" / "x_cache" / f"{key}.json"
    if items:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched": datetime.now(timezone.utc).isoformat(), "items": items},
                                   ensure_ascii=False), encoding="utf-8")
        return items, {}
    if path.exists():
        c = json.loads(path.read_text(encoding="utf-8"))
        return c["items"], {"stale": True, "fetched": c["fetched"]}
    return [], {}


def _registry() -> list[dict]:
    return yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))["accounts"]


def _find(name_or_handle: str) -> dict | None:
    k = name_or_handle.lower().lstrip("@")
    for a in _registry():
        if k in (a["handle"].lower(), a["name"].lower(), str(a.get("ticker", "")).lower()):
            return a
    return None


@server.tool()
def key_status() -> dict:
    """Which official-data API keys are configured (true/false only; values are never returned)."""
    return load_keys()


@server.tool()
def list_official_accounts(group: str = "") -> list[dict]:
    """Official X accounts in the registry (companies, US agencies, investors), optionally one group:
    company, agency, person. Each entry says how it was verified."""
    return [a for a in _registry() if not group or a["group"] == group]


@server.tool()
def official_posts(account: str, limit: int = 10) -> dict:
    """Recent posts of one registered official account, by name, handle or ticker (e.g. 'NVIDIA',
    'CoreWeave', 'BLS_gov', 'CRWV'). Unregistered handles are refused: use x_search for those."""
    from .sources import reach
    a = _find(account)
    if not a:
        return {"error": f"{account!r} is not in the registry; add it after verifying the profile URL"}
    j = reach.run("twitter", "tweets", a["handle"], "--limit", str(min(limit, 40)), timeout=90)
    posts, stale = _x_cache(f"posts_{a['handle']}", j.get("items") or [])
    return {"account": a, "posts": posts, "error": j.get("error"), **stale,
            "note": "Posts are leads. Check figures against the filing or release they refer to."}


@server.tool()
def x_search(query: str, limit: int = 10) -> dict:
    """Search X. Results from unregistered accounts are unverified leads."""
    from .sources import reach
    official = {a["handle"].lower() for a in _registry()}
    items = reach.x_search(query, min(limit, 40))
    for i in items:
        handle = str((i.get("raw") or {}).get("screen_name") or i.get("author") or "").lower()
        i["official_account"] = handle in official
    return {"query": query, "items": items}


@server.tool()
def sec_recent_filings(ticker: str, days: int = 30, form: str = "8-K") -> list[dict]:
    """A company's recent SEC filings (default 8-K; use 6-K for foreign filers such as NBIS, TSM, ASML)
    with item codes (2.02 results, 1.01 material agreement, 2.03 new debt) and press-release exhibits."""
    from .sources import news
    return news.recent_filings(ticker, days, form)


@server.tool()
def sec_press_release(ticker: str, accession: str) -> dict:
    """Text of the press-release exhibits (EX-99) of one 8-K/6-K, by accession number."""
    from .sources import news
    return news.exhibit_text(ticker, accession)


@server.tool()
def company_quarterly(ticker: str, concept: str = "us-gaap:Revenues", cumulative: bool = False,
                      last: int = 8) -> dict:
    """Quarterly values of one XBRL concept from SEC filings. Capex:
    us-gaap:PaymentsToAcquirePropertyPlantAndEquipment with cumulative=true."""
    from .sources import sec
    obs, label = sec.quarterly_series(ticker, concept, cumulative)
    return {"source": label, "quarters": [{"period_end": str(d), "value": v} for d, v in obs[-last:]]}


@server.tool()
def taiwan_monthly_revenue(stock_id: str, months: int = 15) -> dict:
    """Monthly revenue (TWD) of a TWSE/TPEx company, e.g. 2330 TSMC, 2382 Quanta, 6669 Wiwynn."""
    from .sources import twrev
    obs, label = twrev.monthly_revenue(stock_id, date(date.today().year - 2, 1, 1))
    return {"source": label, "months": [{"month": str(d)[:7], "revenue": v} for d, v in obs[-months:]]}


@server.tool()
def official_series(provider: str, series_id: str, last: int = 24) -> dict:
    """A government series from the agency's own endpoint: provider fred, bls, eia, or census (series_id =
    a column of the private construction table: 'Data center', 'Office', 'Power', 'Manufacturing')."""
    from .sources import official
    if provider == "fred":
        obs, label, _ = official.fred_obs(series_id)
    elif provider == "bls":
        obs, label = official.bls_obs(series_id, date.today().year - 3, date.today().year)
    elif provider == "census":
        from .sources import census
        obs, label, _ = census.construction_series(series_id)
    else:
        obs, label = official.eia_obs(series_id)
    return {"source": label, "observations": [{"date": str(d), "value": v} for d, v in obs[-last:]]}


@server.tool()
def investor_13f(holder_cik: str) -> dict:
    """Latest 13F holdings of an institutional investor by CIK (Berkshire 0001067983), top 25 by value."""
    from openbb import obb
    df = obb.sec.form_13f(symbol=holder_cik, provider="sec").to_dataframe()
    top = df.groupby(["issuer", "cusip"], as_index=False)[["value", "principal_amount"]].sum() \
            .sort_values("value", ascending=False).head(25)
    return {"source": f"SEC 13F-HR CIK {holder_cik}", "period": str(df["period_ending"].max()),
            "holdings": json.loads(top.to_json(orient="records"))}


@server.tool()
def read_url(url: str) -> dict:
    """Full text of a public page or PDF (investor letter, IR page, agency release) via Agent Reach."""
    from .sources import web
    text = web.fetch_text(url)
    return {"url": url, "text": (text or "")[:30000], "error": None if text else "could not read"}


@server.tool()
def watchlist_latest() -> dict:
    """Most recent AI-compute watchlist snapshot (latest value and YoY per company/series)."""
    files = sorted((ROOT / "data").glob("watchlist_ai_compute_*.csv"))
    if not files:
        return {"error": "no snapshot yet: run python -m irk.collect watchlist watchlists/ai_compute.yaml"}
    import pandas as pd
    df = pd.read_csv(files[-1])
    return {"file": files[-1].name, "rows": json.loads(df.to_json(orient="records"))}


@server.tool()
def observation_journal() -> dict:
    """Score the observation journal (HIT/MISS/PENDING) against official data."""
    from .observe import Observation, run
    spec = yaml.safe_load((ROOT / "observations" / "ai_compute.yaml").read_text(encoding="utf-8"))
    rows = run([Observation(**o) for o in spec["observations"]])
    return {"rows": json.loads(json.dumps(rows, default=str))}


def _items(j: dict) -> list[dict]:
    return j.get("items") or (j.get("result") or {}).get("items") or []


@server.tool()
def lead_search(query: str, platforms: str = "x,reddit,web,youtube", limit: int = 8) -> dict:
    """Search the same keywords across X, Reddit, the web and YouTube for what people have written,
    including second-hand mentions of paywalled research (e.g. 'SemiAnalysis H100 rental price').
    Every result is an UNVERIFIED LEAD (tier C): use it only after two independent sources agree or a
    primary source confirms it. Do not collect leaked full copies of paywalled reports; quote only
    what people published themselves, with a link."""
    from .sources import reach
    official = {a["handle"].lower() for a in _registry()}
    out = {}
    for p in [x.strip() for x in platforms.split(",") if x.strip()]:
        if p == "x":
            j = reach.run("twitter", "search", query, "--limit", str(limit), timeout=90)
        elif p in ("reddit", "web", "youtube"):
            j = reach.run(p, "search", query, "--limit", str(limit), timeout=90)
        else:
            continue
        items = _items(j)
        for i in items:
            handle = str((i.get("raw") or {}).get("screen_name") or i.get("author") or "").lower()
            i["official_account"] = p == "x" and handle in official
            i["tier"] = "lead"
        out[p] = {"items": items, "error": j.get("error")}
    return {"query": query, "results": out,
            "rule": "Leads only. Confirm with a filing, agency data, or two independent sources."}


@server.tool()
def youtube_transcript(target: str, lang: str = "en") -> dict:
    """Subtitles of a YouTube video (earnings call, keynote, conference talk) by URL or id."""
    from .sources import reach
    j = reach.run("youtube", "subtitle", target, "--lang", lang, timeout=180)
    return {"target": target, "items": _items(j), "error": j.get("error")}


@server.tool()
def linkedin_jobs(query: str, location: str = "", limit: int = 15) -> dict:
    """Public LinkedIn job posts, e.g. 'CoreWeave data center' to see where a company is hiring."""
    from .sources import reach
    args = ["linkedin", "jobs", query, "--limit", str(limit)] + (["--location", location] if location else [])
    j = reach.run(*args, timeout=120)
    return {"query": query, "items": _items(j), "error": j.get("error")}


@server.tool()
def insider_trades(ticker: str, limit: int = 50) -> dict:
    """Recent SEC Form 3/4/5 insider transactions for a company."""
    from openbb import obb
    df = obb.sec.insider_trading(symbol=ticker, limit=limit, provider="sec").to_dataframe()
    keep = [c for c in ["filing_date", "transaction_date", "owner_name", "owner_title", "transaction_type",
                        "acquisition_or_disposition", "securities_transacted", "transaction_price",
                        "securities_owned", "filing_url"] if c in df.columns]
    return {"source": f"SEC Form 4 {ticker} via OpenBB",
            "trades": json.loads(df[keep].to_json(orient="records", date_format="iso"))}


@server.tool()
def treasury_yields(last: int = 10) -> dict:
    """US Treasury yield curve (Federal Reserve H.15), most recent days."""
    from openbb import obb
    df = obb.federal_reserve.treasury_rates().to_dataframe().tail(last)
    return {"source": "Federal Reserve H.15 via OpenBB",
            "rows": json.loads(df.reset_index().to_json(orient="records", date_format="iso"))}


REV_CONCEPTS = ["us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax", "us-gaap:Revenues"]


@server.tool()
def industry_market_view(link: str = "") -> dict:
    """For each US company in the AI-compute watchlist (or one link, e.g. 'Servers', 'Neoclouds'):
    TTM revenue and its YoY growth from SEC filings, market cap, price/sales, and 3-month and 1-year
    price change. 'gap' = 1-year price change minus TTM revenue growth: a large positive gap means
    the market has priced in more than reported growth so far; negative means less."""
    from .collect import fetch_item
    from .sources import market
    spec = yaml.safe_load((ROOT / "watchlists" / "ai_compute.yaml").read_text(encoding="utf-8"))
    names = {}
    for lk in spec["links"]:
        if link and link.lower() not in lk["name"].lower():
            continue
        for it in lk["items"]:
            if it["kind"] == "sec_quarter":
                names.setdefault(it["ticker"], (lk["name"], it["name"]))
    if not names:
        return {"error": f"no US companies in link {link!r}"}
    px = market.prices(list(names), date.today() - timedelta(days=375))
    rows = []
    for tk, (lk, nm) in names.items():
        row = {"ticker": tk, "name": nm.split(" capex")[0].split(" revenue")[0], "link": lk}
        try:
            q, _ = fetch_item({"kind": "sec_quarter", "ticker": tk, "concept": REV_CONCEPTS})
            ttm, g = market.ttm_growth(q)
            mc = market.market_cap(tk)
            row.update(ttm_revenue=ttm, ttm_revenue_growth_pct=g, market_cap=mc,
                       price_to_sales=round(mc / ttm, 1) if mc and ttm else None,
                       price_3m_pct=market.pct_change_over(px[tk], 91) if tk in px else None,
                       price_1y_pct=market.pct_change_over(px[tk], 365) if tk in px else None)
            if row["price_1y_pct"] is not None and g is not None:
                row["gap"] = round(row["price_1y_pct"] - g, 1)
        except Exception as e:
            row["error"] = str(e)[:150]
        rows.append(row)
    return {"rows": rows, "sources": "revenue: SEC XBRL (primary); prices and market cap: Yahoo via yfinance (secondary)",
            "caution": "Price/sales and the gap describe expectations, not value; compare within a link."}


@server.tool()
def short_interest(ticker: str, last: int = 6) -> dict:
    """FINRA short interest (official, twice monthly): shares short, change, days to cover."""
    from .sources import market
    df = market.short_interest(ticker).tail(last)
    return {"source": f"FINRA short interest {ticker} via OpenBB",
            "rows": json.loads(df.to_json(orient="records", date_format="iso"))}


@server.tool()
def options_implied_move(ticker: str, min_days: int = 7) -> dict:
    """Move the options market prices in by the first expiry at least min_days out (ATM straddle / spot)."""
    from .sources import market
    return market.implied_move(ticker, min_days)


@server.tool()
def analyst_consensus(ticker: str) -> dict:
    """Analyst price targets, rating and revenue estimates (Yahoo via yfinance, secondary)."""
    from .sources import market
    return json.loads(json.dumps(market.consensus(ticker), default=str))


@server.tool()
def market_prices(tickers: str, days: int = 365) -> dict:
    """Daily closing prices (adjusted) for comma-separated tickers, with 3-month and 1-year change."""
    from .sources import market
    tk = [t.strip().upper() for t in tickers.split(",") if t.strip()]
    df = market.prices(tk, date.today() - timedelta(days=days + 10))
    summary, missing = {}, []
    for t in tk:
        s = df[t].dropna() if t in df else pd.Series(dtype=float)
        if s.empty:
            missing.append(t)
            continue
        summary[t] = {"last": round(float(s.iloc[-1]), 2), "last_date": str(s.index[-1].date()),
                      "chg_3m_pct": market.pct_change_over(s, 91), "chg_1y_pct": market.pct_change_over(s, 365)}
    return {"source": "Yahoo via yfinance (secondary)", "summary": summary,
            "missing": missing, "note": "missing = no data from Yahoo after retries (rate limit or bad ticker)"}


@server.tool()
def data_center_construction(months: int = 24) -> dict:
    """US private data-center construction spending (Census, seasonally adjusted annual rate, USD),
    with preliminary/revised flags. Also: column='Office', 'Power', 'Manufacturing' via official_series."""
    from .sources import census
    obs, label, status = census.construction_series("Data center")
    return {"source": label, "unit": "USD, seasonally adjusted annual rate",
            "observations": [{"month": str(d)[:7], "value": v, "status": status.get(str(d), "final")}
                             for d, v in obs[-months:]]}


@server.tool()
def us_imports_by_country(hs: str = "847150", month: str = "") -> dict:
    """US monthly imports of one HS product by country (Census). 847150 servers/processing units,
    847330 computer parts, 854231 processors (GPUs/CPUs), 854232 memory. month='YYYY-MM' (default: 3 months ago,
    since trade data is released with about a 5-week lag)."""
    from .sources import census
    if not month:
        m = date.today().replace(day=1) - timedelta(days=60)
        month = f"{m.year}-{m.month:02d}"
    return census.imports_by_country(hs, month)


@server.tool()
def korea_financials(company: str = "SK hynix", year: int = 0, report: str = "Q3") -> dict:
    """Key consolidated accounts of SK hynix or Samsung Electronics (or any OpenDART corp code) from
    their periodic report: report Q1, H1, Q3 or FY. Amounts in KRW."""
    from .sources import dart
    return dart.key_accounts(company, year or date.today().year, report)


def main() -> None:
    import os
    os.chdir(ROOT)  # caches (.cache/) and data/ live in the repo, whatever directory the client starts in
    server.run("stdio")


if __name__ == "__main__":
    main()
