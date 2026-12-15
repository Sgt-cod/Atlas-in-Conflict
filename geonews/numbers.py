"""Numeric grounding: every figure on screen must appear in the evidence text."""
from __future__ import annotations

import math
import re

_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
               "hundred": 100, "dozen": 12})
_MAG = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12}
_NUM = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(thousand|million|billion|trillion|bn|mn|k|m|b)?\b", re.I)
_WORD_NUM = re.compile(r"\b(" + "|".join(sorted(_WORDS, key=len, reverse=True)) + r")\b(?:\s+(thousand|million|billion))?", re.I)
MONTHS = "january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec".split()


def extract_numbers(text: str) -> set[float]:
    out: set[float] = set()
    for m in _NUM.finditer(text):
        base = float((m.group(1) or "0").replace(",", "") + (m.group(2) or ""))
        out.add(base)
        mag = (m.group(3) or "").lower()
        if mag in _MAG:
            out.add(base * _MAG[mag])
    for m in _WORD_NUM.finditer(text):
        v = float(_WORDS[m.group(1).lower()])
        out.add(v)
        if m.group(2):
            out.add(v * _MAG[m.group(2).lower()])
    return out


def parse_value(s: str) -> list[float]:
    """Candidates for a displayed value such as '2.5 million', '47%', '1,200'."""
    return sorted(extract_numbers(s)) if s else []


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)


def is_grounded(value: float | str, evidence_numbers: set[float]) -> bool:
    cands = [value] if isinstance(value, (int, float)) else parse_value(str(value))
    if not cands:
        return False
    return any(_close(c, e) for c in cands for e in evidence_numbers)


def ungrounded_numbers_in(text: str, evidence_numbers: set[float]) -> list[str]:
    """Numbers in `text` that are not in the evidence (years and day-of-month near a month name are allowed)."""
    bad = []
    low = text.lower()
    has_month = any(re.search(rf"\b{m}\b", low) for m in MONTHS)
    for m in _NUM.finditer(text):
        raw = m.group(0)
        base = float((m.group(1)).replace(",", "") + (m.group(2) or ""))
        vals = {base}
        mag = (m.group(3) or "").lower()
        if mag in _MAG:
            vals.add(base * _MAG[mag])
        if 1900 <= base <= 2100 and not m.group(2):
            continue
        if has_month and 1 <= base <= 31 and not m.group(2) and not mag:
            continue
        if not any(_close(v, e) for v in vals for e in evidence_numbers):
            bad.append(raw.strip())
    return bad
