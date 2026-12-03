"""Market data, used to ask one industry question: is the industry's state already in the price?

- Prices, options and analyst consensus: yfinance (github.com/ranaroussi/yfinance, Apache-2.0),
  which reads Yahoo Finance. Secondary data, for personal research; never cited as primary.
- Short interest: FINRA's official twice-monthly file via OpenBB.
- Revenue: SEC XBRL (primary), so valuation ratios rest on filed numbers.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd


def prices(tickers: list[str], start: date) -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(tickers, start=start.isoformat(), auto_adjust=True, progress=False)["Close"]
    return df if isinstance(df, pd.DataFrame) else df.to_frame(tickers[0])


def pct_change_over(series: pd.Series, days: int) -> float | None:
    s = series.dropna()
    if s.empty:
        return None
    past = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    return None if past.empty else round((s.iloc[-1] / past.iloc[-1] - 1) * 100, 1)


def ttm_growth(quarters: list[tuple[date, float]]) -> tuple[float | None, float | None]:
    """(TTM revenue, TTM YoY growth %) from quarterly values; needs 8 quarters."""
    q = sorted(quarters)[-8:]
    if len(q) < 4:
        return None, None
    ttm = sum(v for _, v in q[-4:])
    if len(q) < 8:
        return ttm, None
    prev = sum(v for _, v in q[:4])
    return ttm, round((ttm / prev - 1) * 100, 1) if prev else None


def short_interest(ticker: str) -> pd.DataFrame:
    from openbb import obb
    return obb.finra.equity.shorts.short_interest(symbol=ticker).to_dataframe()


def implied_move(ticker: str, min_days: int = 7) -> dict:
    """At-the-money straddle / spot for the first expiry at least `min_days` out: the move the
    options market prices in by that date (includes any earnings date before it)."""
    import yfinance as yf
    t = yf.Ticker(ticker)
    spot = float(t.history(period="5d")["Close"].iloc[-1])
    expiries = [e for e in t.options if date.fromisoformat(e) >= date.today() + timedelta(days=min_days)]
    if not expiries:
        return {"error": "no listed expiry"}
    exp = expiries[0]
    ch = t.option_chain(exp)
    k = min(ch.calls["strike"], key=lambda s: abs(s - spot))
    call = ch.calls[ch.calls["strike"] == k].iloc[0]
    put = ch.puts[ch.puts["strike"] == k].iloc[0]
    mid = lambda r: (r["bid"] + r["ask"]) / 2 if r["bid"] > 0 and r["ask"] > 0 else r["lastPrice"]
    straddle = float(mid(call) + mid(put))
    return {"ticker": ticker, "spot": round(spot, 2), "expiry": exp, "strike": float(k),
            "straddle": round(straddle, 2), "implied_move_pct": round(straddle / spot * 100, 1),
            "source": "Yahoo Finance option chain via yfinance (secondary, delayed)"}


def consensus(ticker: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(ticker)
    info = t.info
    out = {k: info.get(k) for k in ("targetMeanPrice", "targetLowPrice", "targetHighPrice",
                                     "numberOfAnalystOpinions", "recommendationKey", "currentPrice")}
    try:
        rev = t.revenue_estimate
        out["revenue_estimate"] = rev.reset_index().to_dict(orient="records") if rev is not None else None
    except Exception:
        out["revenue_estimate"] = None
    out["source"] = "Yahoo Finance analyst consensus via yfinance (secondary)"
    return out


def market_cap(ticker: str) -> float | None:
    import yfinance as yf
    return yf.Ticker(ticker).info.get("marketCap")
