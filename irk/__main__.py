"""python -m irk claims/neocloud_2026q4.yaml [--out reports/] [--no-web]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from .ledger import Ledger
from .models import Claim, Evidence, Status, Tier
from .report import render
from .sources import official, sec
from .verify import gather_web_evidence, judge


def main(argv=None) -> int:
    from .config import load_keys
    load_keys()
    ap = argparse.ArgumentParser()
    ap.add_argument("claims")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--db", default="research.duckdb")
    ap.add_argument("--no-web", action="store_true", help="skip fetching cited pages")
    a = ap.parse_args(argv)

    spec = yaml.safe_load(Path(a.claims).read_text(encoding="utf-8"))
    claims = [Claim(**c) for c in spec["claims"]]
    ledger = Ledger(a.db)
    run_id = ledger.start(a.claims)
    verdicts, best = {}, {}

    for c in sorted(claims, key=lambda c: bool(c.formula)):  # inputs before derived claims
        primary = None
        ev = [] if a.no_web or c.formula else gather_web_evidence(c)
        if c.primary and c.primary.kind == "sec_xbrl":
            p = c.primary
            primary = sec.primary_value(p.ticker, p.concept, p.period_end, p.measure, p.cumulative, p.form)
        elif c.primary and c.primary.kind == "sec_text":
            p = c.primary
            hit = sec.filing_text_evidence(p.ticker, p.form, p.filed_from, p.filed_to,
                                           c.value, c.keywords, c.tolerance_pct, c.unit)
            ev.append(Evidence(claim_id=c.id, source=hit["source"], domain="sec.gov", tier=Tier.A,
                               value=c.value, found_in_text=hit["found"], snippet=hit["snippet"]))
        elif c.primary and c.primary.kind in ("series", "sec_13f"):
            p = c.primary
            try:
                primary = (official.series_value(p.provider, p.series_id, p.obs_date, p.scale)
                           if p.kind == "series" else
                           official.form13f_value(p.ticker, p.cusip, p.period_end, p.field))
            except Exception as e:  # missing key, agency API down: say so, never guess
                primary = {"value": None, "source": f"{p.kind} lookup failed: {e}"}
            if p.kind == "series":
                p.period_end = p.obs_date  # judge() compares latest_end with period_end for OUTDATED
        v = judge(c, ev, primary, derived_inputs=best if c.formula else None)
        verdicts[c.id] = v
        if v.best_value is not None and v.status not in (Status.CONTESTED, Status.MISQUOTED):
            best[c.id] = v.best_value
        ledger.add_evidence(run_id, ev)
        ledger.add_verdict(run_id, v)
        print(f"{c.id:<22} {v.status.value:<14} {v.reasons[0] if v.reasons else ''}"[:160])

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    html = render(spec.get("title", "Verification"), run_id, claims, verdicts)
    path = out / f"verification_{run_id}.html"
    path.write_text(html, encoding="utf-8")
    (out / "verification_latest.html").write_text(html, encoding="utf-8")
    changed = ledger.changed_since_last(run_id)
    if changed:
        print("status changed since last run:", changed)
    print("report:", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
