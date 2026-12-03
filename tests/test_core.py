from datetime import date

import pytest

from irk.models import Claim, Evidence, PrimarySpec, Status, Tier
from irk.numbers import close, extract_amounts, find_value_near
from irk.sources.sec import Fact, quarter_value
from irk.verify import judge


# ---------- number parsing ----------
@pytest.mark.parametrize("text,expected", [
    ("revenue of $2.58 billion", 2.58e9),
    ("US$2,575 million in revenue", 2.575e9),
    ("約 25.8 億美元", 2.58e9),
    ("backlog 1,040 億", 1.04e11),
    ("raised $3.9bn", 3.9e9),
])
def test_extract_amounts(text, expected):
    vals = [v for v, _, _ in extract_amounts(text)]
    assert any(close(v, expected, 0.5) for v in vals)


def test_number_must_be_near_keyword():
    text = "Revenue was $2.6 billion. " + "x" * 800 + " Unrelated: capex $2.6 billion."
    ok, snip = find_value_near(text, 2.575e9, ["revenue"], 2.0)
    assert ok and "Revenue" in snip
    ok, _ = find_value_near("Capex was $2.6 billion this quarter.", 2.575e9, ["revenue"], 2.0)
    assert not ok


# ---------- YTD -> quarter (cash-flow pitfall) ----------
def F(v, s, e):
    return Fact(v, date.fromisoformat(s) if s else None, date.fromisoformat(e), "acc", "10-Q", date(2026, 1, 1))


def test_quarter_from_ytd_cash_flow():
    facts = [F(7.7e9, "2026-01-01", "2026-03-31"),      # Q1 YTD
             F(14.117e9, "2026-01-01", "2026-06-30"),   # H1 YTD
             F(23.558e9, "2026-01-01", "2026-09-30")]   # 9M YTD
    v, how = quarter_value(facts, date(2026, 6, 30), cumulative=True)
    assert v == pytest.approx(6.417e9) and "derived" in how
    v, _ = quarter_value(facts, date(2026, 9, 30), cumulative=True)
    assert v == pytest.approx(9.441e9)


def test_quarter_direct_income_statement():
    facts = [F(2.575e9, "2026-04-01", "2026-06-30"), F(4.653e9, "2026-01-01", "2026-06-30")]
    v, _ = quarter_value(facts, date(2026, 6, 30), cumulative=False)
    assert v == 2.575e9


# ---------- verdict rules ----------
def claim(**kw):
    base = dict(id="c", statement="s", entity="E", value=100.0, unit="USD")
    base.update(kw)
    return Claim(**base)


def ev(domain, found, tier="C", note=None):
    return Evidence(claim_id="c", source=f"https://{domain}/x", domain=domain, tier=Tier(tier),
                    value=100.0, found_in_text=found, note=note)


def test_primary_match_and_outdated():
    c = claim(primary=PrimarySpec(kind="sec_xbrl", ticker="T", concept="x", period_end=date(2026, 6, 30)))
    v = judge(c, [], {"value": 101.0, "source": "10-Q", "latest_end": date(2026, 6, 30), "latest_value": 101.0})
    assert v.status == Status.VERIFIED
    v = judge(c, [], {"value": 101.0, "source": "10-Q", "latest_end": date(2026, 9, 30), "latest_value": 140.0})
    assert v.status == Status.OUTDATED and v.newer_value == 140.0


def test_primary_mismatch_corrects():
    c = claim(primary=PrimarySpec(kind="sec_xbrl", ticker="T", concept="x", period_end=date(2026, 6, 30)))
    v = judge(c, [], {"value": 150.0, "source": "10-Q", "latest_end": date(2026, 6, 30), "latest_value": 150.0})
    assert v.status == Status.CORRECTED and v.best_value == 150.0


def test_same_domain_counts_once():
    v = judge(claim(), [ev("blog.com", True), ev("blog.com", True)], None)
    assert v.status == Status.SINGLE_SOURCE


def test_two_independent_domains_corroborate():
    v = judge(claim(), [ev("a.com", True, "B"), ev("b.com", True, "C")], None)
    assert v.status == Status.CORROBORATED


def test_tier_a_verifies():
    v = judge(claim(), [ev("sec.gov", True, "A")], None)
    assert v.status == Status.VERIFIED


def test_page_without_number_is_misquoted():
    v = judge(claim(), [ev("a.com", False)], None)
    assert v.status == Status.MISQUOTED


def test_rival_figure_makes_contested():
    v = judge(claim(), [ev("a.com", True), ev("b.com", True, note="rival figure")], None)
    assert v.status == Status.CONTESTED


def test_derived_ratio_recomputed():
    c = claim(id="ratio", value=2.5, unit="x", formula="capex / revenue")
    v = judge(c, [], None, derived_inputs={"capex": 6.417e9, "revenue": 2.575e9})
    assert v.status == Status.VERIFIED and v.best_value == pytest.approx(2.492, rel=1e-3)


@pytest.mark.parametrize("text,unit,expected", [
    ("eventually reach 100 megawatts of power", "W", 1e8),
    ("draw roughly 3.1 to 4.1 GW through 2035", "W", 4.1e9),
    ("reserve margin of 7.1% in 2029", "pct", 7.1),
    ("over 10,000 Blackwell GPUs", "count", 10000),
])
def test_other_units(text, unit, expected):
    assert any(close(v, expected, 0.5) for v, _, _ in extract_amounts(text, unit))


# ---------- official series & 13F ----------
from irk.sources.official import bls_rows_to_obs, holdings_total, series_lookup
import pandas as pd


def test_series_lookup_scales_and_flags_newer():
    obs = [(date(2026, 9, 1), 159000.0), (date(2026, 10, 1), 159119.0)]
    r = series_lookup(obs, date(2026, 9, 1), scale=1000, label="FRED PAYEMS")
    assert r["value"] == 159_000_000 and r["latest_end"] == date(2026, 10, 1)
    assert series_lookup(obs, date(2026, 8, 1))["value"] is None


def test_series_claim_outdated_when_newer_observation():
    c = Claim(id="p", statement="", entity="US", value=159e6, unit="persons",
              primary=PrimarySpec(kind="series", provider="fred", series_id="PAYEMS",
                                  obs_date=date(2026, 9, 1), period_end=date(2026, 9, 1)))
    r = series_lookup([(date(2026, 9, 1), 159000.0), (date(2026, 10, 1), 159119.0)],
                      date(2026, 9, 1), scale=1000)
    assert judge(c, [], r).status == Status.OUTDATED


def test_bls_rows():
    rows = [{"year": "2026", "period": "M10", "value": "159,119"},
            {"year": "2026", "period": "M13", "value": "1"},
            {"year": "2026", "period": "Q3", "value": "2.5"},
            {"year": "2026", "period": "M09", "value": "-"}]
    assert bls_rows_to_obs(rows) == [(date(2026, 1, 1), 1.0), (date(2026, 7, 1), 2.5), (date(2026, 10, 1), 159119.0)]


def test_13f_position_sums_rows():
    df = pd.DataFrame({"cusip": ["037833100", "037833100", "XXX"],
                       "value": [10.0, 5.0, 99.0], "principal_amount": [1, 2, 3]})
    assert holdings_total(df, "037833100", "value") == 15.0
    assert holdings_total(df, "037833100", "shares") == 3
    assert holdings_total(df, "NOPE", "value") is None


def test_ttm_is_not_mistaken_for_ytd():
    # Amazon-style filing: Q1 3-month value plus a trailing-twelve-month figure ending the same day
    facts = [F(24.3e9, "2025-01-01", "2025-03-31"), F(90e9, "2024-04-01", "2025-03-31"),
             F(55e9, "2025-01-01", "2025-06-30"), F(110e9, "2024-07-01", "2025-06-30")]
    assert quarter_value(facts, date(2025, 3, 31), True)[0] == 24.3e9
    assert quarter_value(facts, date(2025, 6, 30), True)[0] == 55e9 - 24.3e9


# ---------- observation journal ----------
from irk.observe import Expect, evaluate


def test_observation_yoy_hit_and_miss():
    obs = [(date(2025, 10, 1), 100.0), (date(2026, 9, 1), 120.0), (date(2026, 10, 1), 130.0)]
    assert evaluate(obs, date(2026, 10, 1), "yoy", Expect(direction="up", threshold_pct=20))["status"] == "HIT"
    assert evaluate(obs, date(2026, 10, 1), "yoy", Expect(direction="up", threshold_pct=40))["status"] == "MISS"
    assert evaluate(obs, date(2026, 11, 1), "yoy", Expect(direction="up"))["status"] == "NO_DATA"
    assert evaluate(obs, date(2026, 10, 1), "level", Expect(direction="down", level=125))["status"] == "MISS"


# ---------- market helpers ----------
from irk.sources.market import pct_change_over, ttm_growth


def test_ttm_growth_and_price_change():
    q = [(date(2025, m, 1), 10.0) for m in (1, 4, 7, 10)] + [(date(2026, m, 1), 15.0) for m in (1, 4, 7, 10)]
    assert ttm_growth(q) == (60.0, 50.0)
    assert ttm_growth(q[:5])[1] is None
    s = pd.Series([100.0, 150.0], index=pd.to_datetime(["2025-12-01", "2026-12-01"]))
    assert pct_change_over(s, 365) == 50.0


# ---------- review fixes ----------
from irk.sources import web as webmod


def test_bls_rows_sorted_oldest_first():
    rows = [{"year": "2026", "period": "M10", "value": "3"}, {"year": "2026", "period": "M08", "value": "1"}]
    assert [d.month for d, _ in bls_rows_to_obs(rows)] == [8, 10]


def test_blocked_site_is_not_routed_around(monkeypatch):
    class Resp:
        status_code = 403
    err = Exception("403"); err.response = Resp()
    def boom(url): raise err
    called = []
    monkeypatch.setattr(webmod, "_get", boom)
    import irk.sources.reach as reach
    monkeypatch.setattr(reach, "read", lambda url: called.append(url) or "text")
    assert webmod.fetch_text("https://example.com/a") is None and not called
    assert webmod.fetch_text("https://example.com/r.pdf") == "text"  # PDFs go to the reader


def test_x_cache_returns_stale_copy(tmp_path, monkeypatch):
    import irk.mcp_server as ms
    monkeypatch.setattr(ms, "ROOT", tmp_path)
    assert ms._x_cache("k", [{"t": 1}]) == ([{"t": 1}], {})
    items, meta = ms._x_cache("k", [])
    assert items == [{"t": 1}] and meta["stale"] is True


# ---------- Census / DART helpers ----------
from irk.sources.census import is_country, parse_month


def test_census_month_and_country_codes():
    assert parse_month("Oct-26p") == (date(2026, 10, 1), "preliminary")
    assert parse_month("Sep-26r") == (date(2026, 9, 1), "revised")
    assert parse_month("Jul-26") == (date(2026, 7, 1), "final")
    assert is_country("2010") and is_country("5830")
    assert not is_country("0026") and not is_country("1XXX") and not is_country("-")


def test_eia_value_field_named_by_measure():
    from irk.sources.official import eia_value
    assert eia_value({"period": "2026-09", "stateid": "US", "sales": 379304.9, "sales-units": "million kWh"}) == 379304.9
    assert eia_value({"period": "2026-09", "value": "5"}) == 5.0
    assert eia_value({"period": "2026-09", "stateDescription": "U.S. Total"}) is None
