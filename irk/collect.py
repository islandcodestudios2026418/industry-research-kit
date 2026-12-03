"""Pull raw official data into data/ for analysis (separate from claim verification).

  python -m irk.collect series fred PAYEMS          # any FRED / BLS / EIA series -> CSV
  python -m irk.collect holders 0001067983          # a big investor's latest 13F (Berkshire)
  python -m irk.collect insiders CRWV               # Form 4 insider trades
  python -m irk.collect treasury                    # Treasury yield curve (Federal Reserve)
  python -m irk.collect read https://.../letter.pdf # investor letter / report text via Agent Reach
  python -m irk.collect x "from:BLS_gov payrolls"   # leads from official X accounts (needs login)
  python -m irk.collect watchlist watchlists/ai_compute.yaml   # latest value + YoY for every link

Every file records where it came from in its name and in a .source.txt next to it.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

OUT = Path("data")


def _save(df: pd.DataFrame, name: str, source: str) -> Path:
    OUT.mkdir(exist_ok=True)
    path = OUT / f"{name}_{date.today()}.csv"
    df.to_csv(path, index=True)
    path.with_suffix(".source.txt").write_text(
        f"{source}\nretrieved {datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8")
    return path


def fetch_item(it: dict) -> tuple[list, str]:
    """One watchlist item -> observations. With a list of concepts, the one with the most recent
    data wins (companies switch tags over time, e.g. NVDA moved from RevenueFromContract... to Revenues)."""
    from .observe import Metric, fetch
    concepts = it.get("concept")
    best: tuple[list, str] = ([], "no data")
    for concept in (concepts if isinstance(concepts, list) else [concepts]):
        m = Metric(kind=it["kind"], stock_id=it.get("stock_id"), ticker=it.get("ticker"), concept=concept,
                   cumulative=it.get("cumulative", False), provider=it.get("provider"),
                   series_id=it.get("series_id"), target=date.today())
        obs, label = fetch(m)
        if obs and (not best[0] or obs[-1][0] > best[0][-1][0]):
            best = (obs, label)
    if not best[0]:
        raise RuntimeError("no data for any concept")
    return best


def watchlist(path: str) -> int:
    """Latest value and YoY change for every item; manual items are listed as gaps."""
    import yaml
    from .observe import OFFSET_DAYS, pick
    spec = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    rows = []
    for link in spec["links"]:
        for it in link["items"]:
            row = {"link": link["name"], "relevance": link["relevance"], "name": it["name"],
                   "country": it["country"], "kind": it["kind"]}
            if it["kind"] == "manual":
                row.update(status="GAP", source=it.get("source", ""))
            else:
                try:
                    obs, label = fetch_item(it)
                    last_d, last_v = obs[-1]
                    base = pick(obs, last_d - timedelta(days=OFFSET_DAYS["yoy"]))
                    row.update(status="OK", source=label, latest_period=last_d, latest_value=last_v,
                               yoy_pct=round((last_v / base[1] - 1) * 100, 1) if base and base[1] else None)
                except Exception as e:
                    row.update(status="ERROR", source=str(e)[:150])
            rows.append(row)
            print(f"{row['status']:<6} {row['country']:<3} {row['name'][:34]:<34} "
                  f"{row.get('latest_period', '')} {row.get('yoy_pct', '')}")
    df = pd.DataFrame(rows)
    out = _save(df.set_index("name"), "watchlist_" + Path(path).stem, f"watchlist {path}")
    print("saved", out)
    return 0


def main(argv=None) -> int:
    from .config import load_keys
    load_keys()
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("series"); s.add_argument("provider", choices=["fred", "bls", "eia"]); s.add_argument("id")
    h = sub.add_parser("holders"); h.add_argument("cik"); h.add_argument("--date")
    i = sub.add_parser("insiders"); i.add_argument("ticker"); i.add_argument("--limit", type=int, default=200)
    sub.add_parser("treasury")
    r = sub.add_parser("read"); r.add_argument("url")
    x = sub.add_parser("x"); x.add_argument("query"); x.add_argument("--limit", type=int, default=20)
    w = sub.add_parser("watchlist"); w.add_argument("path")
    a = ap.parse_args(argv)

    if a.cmd == "watchlist":
        return watchlist(a.path)
    if a.cmd == "series":
        from .sources import official
        if a.provider == "fred":
            obs, label, _ = official.fred_obs(a.id)
        elif a.provider == "bls":
            obs, label = official.bls_obs(a.id, date.today().year - 9, date.today().year)
        else:
            obs, label = official.eia_obs(a.id)
        path = _save(pd.DataFrame(obs, columns=["date", "value"]).set_index("date"), f"{a.provider}_{a.id}", label)
    elif a.cmd in ("holders", "insiders", "treasury"):
        from openbb import obb
        if a.cmd == "holders":
            df = obb.sec.form_13f(symbol=a.cik, date=a.date, provider="sec").to_dataframe()
            path = _save(df, f"13f_{a.cik}", f"SEC 13F-HR CIK {a.cik} via OpenBB")
        elif a.cmd == "insiders":
            df = obb.sec.insider_trading(symbol=a.ticker, limit=a.limit, provider="sec").to_dataframe()
            path = _save(df, f"form4_{a.ticker}", f"SEC Form 3/4/5 {a.ticker} via OpenBB")
        else:
            df = obb.federal_reserve.treasury_rates().to_dataframe()
            path = _save(df, "treasury_rates", "Federal Reserve H.15 via OpenBB")
    elif a.cmd == "read":
        from .sources import reach
        text = reach.read(a.url)
        if not text:
            print("could not read", a.url); return 1
        OUT.mkdir(exist_ok=True)
        path = OUT / (a.url.rstrip("/").split("/")[-1].split("?")[0][:60] + ".txt")
        path.write_text(f"SOURCE: {a.url}\n\n{text}", encoding="utf-8")
    else:
        from .sources import reach
        items = reach.x_search(a.query, a.limit)
        if not items:
            print("no X results (log in to X in Agent Reach's browser for full search)"); return 1
        OUT.mkdir(exist_ok=True)
        path = OUT / f"x_{date.today()}.json"
        path.write_text(json.dumps({"query": a.query, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
