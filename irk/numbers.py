"""Parse figures out of English and Chinese text so different write-ups can be compared.

Money:  "$2.58 billion", "US$2,575 million", "25.8 億美元", "1,040 億"  -> USD
Power:  "4.2 GW", "100 megawatts", "100MW"                           -> watts
Share:  "7.1%", "7.1 percent"                                        -> percent value
Count:  "10,000 GPUs", "1萬顆"                                        -> plain number
"""
from __future__ import annotations

import re

SCALE_EN = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6,
            "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12}
SCALE_ZH = {"萬": 1e4, "億": 1e8, "兆": 1e12}
POWER = {"kw": 1e3, "kilowatt": 1e3, "kilowatts": 1e3, "mw": 1e6, "megawatt": 1e6, "megawatts": 1e6,
         "gw": 1e9, "gigawatt": 1e9, "gigawatts": 1e9}

NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_EN = re.compile(NUM + r"\s?(thousand|million|billion|trillion|bn|mn|tn|[kmb])\b", re.I)
_ZH = re.compile(NUM + r"\s?(萬|億|兆)")
_PLAIN_USD = re.compile(r"\$\s?" + NUM)
_POWER = re.compile(NUM + r"\s?-?\s?(gigawatts?|megawatts?|kilowatts?|GW|MW|kW)\b", re.I)
_PCT = re.compile(NUM + r"\s?(%|percent\b|個百分點)", re.I)
_COUNT = re.compile(NUM)


def _f(s: str) -> float:
    return float(s.replace(",", ""))


def extract_amounts(text: str, unit: str = "USD") -> list[tuple[float, int, int]]:
    """Return (value_in_base_units, start, end) for every figure of the given unit."""
    out = []
    if unit == "USD":
        for m in _EN.finditer(text):
            out.append((_f(m.group(1)) * SCALE_EN[m.group(2).lower()], m.start(), m.end()))
        for m in _ZH.finditer(text):
            out.append((_f(m.group(1)) * SCALE_ZH[m.group(2)], m.start(), m.end()))
        for m in _PLAIN_USD.finditer(text):
            out.append((_f(m.group(1)), m.start(), m.end()))
    elif unit == "W":
        for m in _POWER.finditer(text):
            out.append((_f(m.group(1)) * POWER[m.group(2).lower()], m.start(), m.end()))
    elif unit == "pct":
        for m in _PCT.finditer(text):
            out.append((_f(m.group(1)), m.start(), m.end()))
    else:  # counts, ratios, prices per hour
        for m in _ZH.finditer(text):
            out.append((_f(m.group(1)) * SCALE_ZH[m.group(2)], m.start(), m.end()))
        for m in _COUNT.finditer(text):
            out.append((_f(m.group(1)), m.start(), m.end()))
    return out


def close(a: float, b: float, tolerance_pct: float) -> bool:
    if a == 0 or b == 0:
        return a == b
    return abs(a - b) / max(abs(a), abs(b)) * 100 <= tolerance_pct


def find_value_near(text: str, value: float, keywords: list[str], tolerance_pct: float,
                    window: int = 300, unit: str = "USD") -> tuple[bool, str | None]:
    """Does the text state `value` (within tolerance) near any of the keywords?

    Rounding in prose ("$2.6 billion" for 2.575) is allowed through the tolerance; the keyword
    window stops us matching an unrelated number elsewhere on the page.
    """
    low = text.lower()
    for amount, s, e in extract_amounts(text, unit):
        if not close(amount, value, tolerance_pct):
            continue
        ctx = low[max(0, s - window): e + window]
        if not keywords or any(k.lower() in ctx for k in keywords):
            return True, text[max(0, s - 120): e + 120].replace("\n", " ")
    return False, None
