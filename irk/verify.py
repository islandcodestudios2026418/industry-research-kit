"""The skeptical part: decide what each claim is worth.

Rules, strictest first:
1. A primary filing settles the number. Match -> VERIFIED (or OUTDATED if a newer period exists);
   mismatch -> CORRECTED, and the primary value replaces the claim.
2. Without a primary, every cited page is fetched and must actually contain the number near the
   topic words. A page that doesn't is MISQUOTED evidence, not support.
3. Support only counts once per registrable domain (syndicated copies are not independent).
   One tier-A page -> VERIFIED; two independent domains -> CORROBORATED; one -> SINGLE_SOURCE.
4. A rival figure that a fetched page really states -> CONTESTED. Rival figures are reported side by
   side, never averaged.
5. Derived numbers (ratios) are recomputed from the best values of their inputs.
"""
from __future__ import annotations

from .models import Claim, Evidence, Status, Tier, Verdict
from .numbers import close, find_value_near
from .sources import web


def gather_web_evidence(claim: Claim) -> list[Evidence]:
    ev: list[Evidence] = []
    targets = [(u, claim.value, None) for u in claim.cited] + \
              [(c["url"], float(c["value"]), "rival") for c in claim.conflicting]
    for url, value, role in targets:
        text = web.fetch_text(url)
        if text is None:
            ev.append(Evidence(claim_id=claim.id, source=url, domain=web.domain(url),
                               tier=Tier(web.tier(url, claim.entity_domains)), value=value,
                               found_in_text=None, note="fetch failed / blocked" + (" (rival)" if role else "")))
            continue
        found, snip = (find_value_near(text, value, claim.keywords, claim.tolerance_pct, unit=claim.unit)
                       if value is not None else (None, None))
        ev.append(Evidence(claim_id=claim.id, source=url, domain=web.domain(url),
                           tier=Tier(web.tier(url, claim.entity_domains)), value=value,
                           found_in_text=found, snippet=snip, note="rival figure" if role else None))
        # a cited page may itself state a rival figure: that must surface, not be ignored
        if role is None:
            for rv in {float(c["value"]) for c in claim.conflicting}:
                r_found, r_snip = find_value_near(text, rv, claim.keywords, claim.tolerance_pct, unit=claim.unit)
                if r_found:
                    ev.append(Evidence(claim_id=claim.id, source=url, domain=web.domain(url),
                                       tier=Tier(web.tier(url, claim.entity_domains)), value=rv,
                                       found_in_text=True, snippet=r_snip, note="rival figure"))
    return ev


def judge(claim: Claim, evidence: list[Evidence], primary: dict | None,
          derived_inputs: dict[str, float] | None = None) -> Verdict:
    reasons: list[str] = []

    # 5. derived numbers
    if claim.formula and derived_inputs is not None:
        try:
            computed = eval(claim.formula, {"__builtins__": {}}, derived_inputs)  # formula is from our own YAML
        except Exception as e:  # missing input
            return Verdict(claim_id=claim.id, status=Status.UNVERIFIABLE, claimed=claim.value,
                           best_value=None, best_source=None, reasons=[f"cannot compute {claim.formula}: {e}"])
        ok = claim.value is not None and close(claim.value, computed, claim.tolerance_pct)
        reasons.append(f"recomputed {claim.formula} = {computed:.3g} from verified inputs")
        return Verdict(claim_id=claim.id, status=Status.VERIFIED if ok else Status.CORRECTED,
                       claimed=claim.value, best_value=computed, best_source="derived", reasons=reasons)

    # 1. primary filing
    if primary and primary.get("value") is not None:
        pv = primary["value"]
        newer = (primary.get("latest_end") and claim.primary and primary["latest_end"] > claim.primary.period_end)
        if claim.value is not None and close(claim.value, pv, claim.tolerance_pct):
            status = Status.OUTDATED if newer else Status.VERIFIED
            reasons.append(f"matches primary ({primary['source']})")
        else:
            status = Status.CORRECTED
            reasons.append(f"primary says {pv:,.0f} ({primary['source']}); claim said "
                           f"{claim.value:,.0f}" if claim.value is not None else "claim had no value")
        if newer:
            reasons.append(f"newer period available: {primary['latest_end']} = {primary['latest_value']:,.0f}")
        rivals = [e for e in evidence if e.note == "rival figure" and e.found_in_text]
        if rivals:
            reasons.append("rival figures in secondary sources ignored: primary filing settles it")
        return Verdict(claim_id=claim.id, status=status, claimed=claim.value, best_value=pv,
                       best_source=primary["source"],
                       newer_value=primary.get("latest_value") if newer else None,
                       newer_period=str(primary.get("latest_end")) if newer else None, reasons=reasons)
    if primary is not None:
        reasons.append(f"primary lookup returned nothing ({primary.get('source')})")

    # 2-4. secondary evidence
    support = [e for e in evidence if e.note is None and e.found_in_text]
    misquoted = [e for e in evidence if e.note is None and e.found_in_text is False]
    failed = [e for e in evidence if e.found_in_text is None]
    rivals = [e for e in evidence if e.note == "rival figure" and e.found_in_text]
    domains = {e.domain for e in support}
    for e in misquoted:
        reasons.append(f"{e.domain}: page fetched but the number is not stated near the topic")
    for e in failed:
        reasons.append(f"{e.domain}: could not fetch ({e.note})")

    if rivals:
        reasons.append("rival figure confirmed on: " + ", ".join(sorted({e.domain for e in rivals})))
        status = Status.CONTESTED
    elif any(e.tier == Tier.A for e in support):
        status = Status.VERIFIED
    elif len(domains) >= 2:
        status = Status.CORROBORATED
    elif len(domains) == 1:
        status = Status.SINGLE_SOURCE
    elif misquoted:
        status = Status.MISQUOTED
    else:
        status = Status.UNVERIFIABLE
    if support:
        reasons.append("supported by: " + ", ".join(f"{e.domain} [{e.tier.value}]" for e in support))
    best = support[0] if support else None
    return Verdict(claim_id=claim.id, status=status, claimed=claim.value,
                   best_value=claim.value if support else None,
                   best_source=best.source if best else None, reasons=reasons)
