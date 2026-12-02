"""Render the verification table (Jinja2)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from jinja2 import Environment

from .models import Claim, Evidence, Verdict

COLORS = {"VERIFIED": "#2e7d32", "CORRECTED": "#b71c1c", "OUTDATED": "#e65100", "CORROBORATED": "#558b2f",
          "CONTESTED": "#6a1b9a", "SINGLE_SOURCE": "#b26a00", "MISQUOTED": "#c62828", "UNVERIFIABLE": "#616161"}

TEMPLATE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{{ title }}</title>
<style>
@page{size:A4 landscape;margin:12mm}body{font-family:"Microsoft JhengHei",Calibri,Arial,sans-serif;font-size:9pt;color:#1a1a1a}
h1{font-size:15pt;color:#12355b;margin:0}.sub{color:#555;margin:2px 0 8px}
table{width:100%;border-collapse:collapse;margin-top:6px}th,td{border:1px solid #cfd8e3;padding:4px 5px;vertical-align:top;text-align:left}
th{background:#e9eff7}.b{color:#fff;border-radius:3px;padding:1px 5px;font-weight:700;font-size:8pt;white-space:nowrap}
.sum span{display:inline-block;margin-right:10px}.r{font-size:8pt;color:#333}.num{white-space:nowrap}
</style></head><body>
<h1>{{ title }}</h1>
<div class="sub">Run {{ run_id }} · generated {{ now }} · {{ claims|length }} claims · rules: primary filing settles numbers; cited pages must state the number; one vote per domain; rivals shown, never averaged</div>
<div class="sum">{% for s, n in counts %}<span><span class="b" style="background:{{ colors[s] }}">{{ s }}</span> {{ n }}</span>{% endfor %}</div>
<table><tr><th style="width:4%">ID</th><th style="width:24%">Claim</th><th style="width:9%">Status</th><th style="width:9%">Claimed</th><th style="width:9%">Best value</th><th style="width:10%">Newer data</th><th>Why</th></tr>
{% for c in claims %}{% set v = verdicts[c.id] %}<tr>
<td>{{ c.id }}</td><td>{{ c.statement }}<div class="r">{{ c.entity }}{% if c.period %} · {{ c.period }}{% endif %}</div></td>
<td><span class="b" style="background:{{ colors[v.status.value] }}">{{ v.status.value }}</span></td>
<td class="num">{{ fmt(v.claimed, c.unit) }}</td><td class="num">{{ fmt(v.best_value, c.unit) }}</td>
<td class="num">{% if v.newer_value is not none %}{{ fmt(v.newer_value, c.unit) }}<div class="r">{{ v.newer_period }}</div>{% endif %}</td>
<td class="r">{% for r in v.reasons %}• {{ r }}<br>{% endfor %}{% if v.best_source %}<b>source:</b> {{ v.best_source }}{% endif %}</td></tr>
{% endfor %}</table></body></html>"""


def fmt(x, unit):
    if x is None:
        return "—"
    if unit == "x":
        return f"{x:.2f}×"
    if unit == "USD":
        return f"${x/1e9:,.2f}B" if abs(x) >= 1e9 else f"${x/1e6:,.1f}M"
    if unit == "W":
        return f"{x/1e9:,.1f} GW"
    if unit == "pct":
        return f"{x:.1f}%"
    return f"{x:,.4g} {unit}"


def render(title: str, run_id: str, claims: list[Claim], verdicts: dict[str, Verdict]) -> str:
    counts = sorted(Counter(v.status.value for v in verdicts.values()).items())
    return Environment(autoescape=True).from_string(TEMPLATE).render(
        title=title, run_id=run_id, now=datetime.now().strftime("%Y-%m-%d %H:%M"), claims=claims,
        verdicts=verdicts, counts=counts, colors=COLORS, fmt=fmt)
