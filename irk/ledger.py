"""Append-only DuckDB ledger: every run keeps its claims, evidence and verdicts, so a conclusion
can always be traced back to what was fetched, when, and why it was judged that way."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import duckdb

from .models import Evidence, Verdict

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(run_id VARCHAR, started TIMESTAMP, claims_file VARCHAR);
CREATE TABLE IF NOT EXISTS evidence(run_id VARCHAR, claim_id VARCHAR, source VARCHAR, domain VARCHAR,
  tier VARCHAR, value DOUBLE, found_in_text BOOLEAN, snippet VARCHAR, note VARCHAR, retrieved_at TIMESTAMP);
CREATE TABLE IF NOT EXISTS verdicts(run_id VARCHAR, claim_id VARCHAR, status VARCHAR, claimed DOUBLE,
  best_value DOUBLE, best_source VARCHAR, newer_value DOUBLE, newer_period VARCHAR, reasons VARCHAR);
"""


class Ledger:
    def __init__(self, path: str = "research.duckdb"):
        self.con = duckdb.connect(path)
        self.con.execute(SCHEMA)

    def start(self, claims_file: str) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        self.con.execute("INSERT INTO runs VALUES (?, ?, ?)", [run_id, datetime.now(timezone.utc), claims_file])
        return run_id

    def add_evidence(self, run_id: str, ev: list[Evidence]) -> None:
        for e in ev:
            self.con.execute("INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?)",
                             [run_id, e.claim_id, e.source, e.domain, e.tier.value, e.value,
                              e.found_in_text, e.snippet, e.note, e.retrieved_at])

    def add_verdict(self, run_id: str, v: Verdict) -> None:
        self.con.execute("INSERT INTO verdicts VALUES (?,?,?,?,?,?,?,?,?)",
                         [run_id, v.claim_id, v.status.value, v.claimed, v.best_value, v.best_source,
                          v.newer_value, v.newer_period, json.dumps(v.reasons, ensure_ascii=False)])

    def changed_since_last(self, run_id: str) -> list[tuple]:
        """Claims whose status changed versus the previous run: what to re-read first."""
        return self.con.execute("""
            WITH r AS (SELECT run_id FROM runs ORDER BY started DESC LIMIT 2)
            SELECT a.claim_id, b.status AS before, a.status AS now
            FROM verdicts a JOIN verdicts b USING (claim_id)
            WHERE a.run_id = ? AND b.run_id = (SELECT min(run_id) FROM r) AND a.status <> b.status
        """, [run_id]).fetchall()
