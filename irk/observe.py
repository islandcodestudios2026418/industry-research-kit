"""Observation journal: turn something noticed into a forecast that data later settles.

    python -m irk.observe observations/ai_compute.yaml

Each entry records what was seen, the hypothesis, the metric that will settle it, the
comparison (yoy / qoq / mom / level) and when to check. Due entries are scored HIT or MISS
against official data; entries not yet due stay PENDING. Results are written to
reports/observations_latest.md, so the hit rate per kind of observation builds up over time.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field

OFFSET_DAYS = {"mom": 30, "qoq": 91, "yoy": 365}


class Metric(BaseModel):
    kind: Literal["tw_revenue", "sec_quarter", "series"]
    stock_id: Optional[str] = None      # tw_revenue
    ticker: Optional[str] = None        # sec_quarter
    concept: Optional[str] = None
    cumulative: bool = False
    provider: Optional[Literal["fred", "bls", "eia", "census"]] = None  # series
    series_id: Optional[str] = None
    target: date                        # month (first day) or quarter end being judged


class Expect(BaseModel):
    direction: Literal["up", "down"]
    threshold_pct: float = 0.0          # change must beat this, e.g. 20 = more than +20%
    level: Optional[float] = None       # compare == "level": value above/below this


class Observation(BaseModel):
    id: str
    date: date
    observed: str
    source: str = ""                    # where it was seen: field note, X lead URL, call transcript
    hypothesis: str
    metric: Metric
    compare: Literal["yoy", "qoq", "mom", "level"] = "yoy"
    expect: Expect
    check_after: date
    tags: list[str] = Field(default_factory=list)


def pick(obs: list[tuple[date, float]], target: date, tol_days: int = 15) -> tuple[date, float] | None:
    near = [(abs((d - target).days), d, v) for d, v in obs if abs((d - target).days) <= tol_days]
    return (min(near)[1], min(near)[2]) if near else None


def evaluate(obs: list[tuple[date, float]], target: date, compare: str, expect: Expect) -> dict:
    cur = pick(obs, target, 0 if compare == "level" else 15)
    if cur is None:
        return {"status": "NO_DATA", "detail": f"no value for {target} yet"}
    if compare == "level":
        ok = cur[1] > expect.level if expect.direction == "up" else cur[1] < expect.level
        return {"status": "HIT" if ok else "MISS", "detail": f"{cur[0]}: {cur[1]:,.4g} vs level {expect.level:,.4g}"}
    base = pick(obs, cur[0] - timedelta(days=OFFSET_DAYS[compare]))
    if base is None or base[1] == 0:
        return {"status": "NO_DATA", "detail": f"no base value for {compare}"}
    chg = (cur[1] / base[1] - 1) * 100
    ok = chg > expect.threshold_pct if expect.direction == "up" else chg < -expect.threshold_pct
    return {"status": "HIT" if ok else "MISS", "change_pct": chg,
            "detail": f"{compare} {chg:+.1f}% ({base[0]} {base[1]:,.4g} -> {cur[0]} {cur[1]:,.4g}); "
                      f"needed {'>' if expect.direction == 'up' else '<'} "
                      f"{'+' if expect.direction == 'up' else '-'}{expect.threshold_pct:g}%"}


def fetch(m: Metric) -> tuple[list[tuple[date, float]], str]:
    if m.kind == "tw_revenue":
        from .sources import twrev
        return twrev.monthly_revenue(m.stock_id, date(m.target.year - 2, 1, 1))
    if m.kind == "sec_quarter":
        from .sources import sec
        return sec.quarterly_series(m.ticker, m.concept, m.cumulative)
    from .sources import official
    if m.provider == "fred":
        obs, label, _ = official.fred_obs(m.series_id)
        return obs, label
    if m.provider == "bls":
        return official.bls_obs(m.series_id, m.target.year - 2, date.today().year)
    if m.provider == "census":  # series_id = column of the private construction table, e.g. "Data center"
        from .sources import census
        obs, label, _ = census.construction_series(m.series_id)
        return obs, label
    return official.eia_obs(m.series_id)


def run(entries: list[Observation], today: date | None = None) -> list[dict]:
    today = today or date.today()
    out = []
    for e in entries:
        row = {"id": e.id, "hypothesis": e.hypothesis, "check_after": e.check_after, "tags": e.tags}
        if today < e.check_after:
            row.update(status="PENDING", detail=f"check on/after {e.check_after}", source="")
        else:
            try:
                obs, label = fetch(e.metric)
                row.update(evaluate(obs, e.metric.target, e.compare, e.expect), source=label)
            except Exception as ex:  # missing key, API down: say so, never guess
                row.update(status="ERROR", detail=str(ex)[:200], source="")
        out.append(row)
    return out


def render_md(title: str, rows: list[dict]) -> str:
    done = [r for r in rows if r["status"] in ("HIT", "MISS") and "pipeline-test" not in r["tags"]]
    hits = sum(r["status"] == "HIT" for r in done)
    lines = [f"# {title}", "", f"Run {date.today()}. Scored {len(done)}, hits {hits}"
             + (f" ({hits / len(done):.0%})" if done else "") + ".", "",
             "| id | status | hypothesis | result | source |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} | {r['status']} | {r['hypothesis']} | {r['detail']} | {r['source']} |")
    tags: dict[str, list[str]] = {}
    for r in done:
        for t in r["tags"]:
            tags.setdefault(t, []).append(r["status"])
    if tags:
        lines += ["", "| tag | scored | hit rate |", "|---|---|---|"]
        lines += [f"| {t} | {len(s)} | {s.count('HIT') / len(s):.0%} |" for t, s in sorted(tags.items())]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    from .config import load_keys
    load_keys()
    ap = argparse.ArgumentParser()
    ap.add_argument("journal")
    ap.add_argument("--out", default="reports")
    a = ap.parse_args(argv)
    spec = yaml.safe_load(Path(a.journal).read_text(encoding="utf-8"))
    rows = run([Observation(**o) for o in spec["observations"]])
    for r in rows:
        print(f"{r['id']:<28} {r['status']:<8} {r['detail']}"[:170])
    Path(a.out).mkdir(exist_ok=True)
    (Path(a.out) / "observations_latest.md").write_text(render_md(spec.get("title", "Observations"), rows),
                                                        encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
