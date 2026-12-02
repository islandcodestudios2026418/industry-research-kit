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
