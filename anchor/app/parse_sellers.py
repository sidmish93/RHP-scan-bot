"""Selling shareholders from the cover of a red herring prospectus."""

from __future__ import annotations

import re

from .models import Shareholder

_TOKEN = r"[A-Z][A-Za-z0-9.&'’()/\-]*"
_NAME = rf"({_TOKEN}(?:\s+(?!Promoter\b|Investor\b|Other\b|Selling\b){_TOKEN}){{0,12}})"
_ROW = re.compile(
    rf"{_NAME}\s+((?:Promoter|Investor|Other)\s+)?"
    rf"Selling\s+Shareholders?\s+Up\s*to\s+([\d,]+)\s+(?:Equity\s+)?Shares",
    re.I,
)


def selling_shareholders(text: str) -> list[Shareholder]:
    window = text or ""
    start = re.search(r"details of offer for sale", window, re.I)
    if start:
        window = window[start.start() : start.start() + 5000]
        end = re.search(r"risks in relation|general risk|book running lead", window[60:], re.I)
        if end:
            window = window[: 60 + end.start()]
    flat = re.sub(r"\s+", " ", window)
    found: list[Shareholder] = []
    seen: set[str] = set()
    for match in _ROW.finditer(flat):
        name = re.sub(r"\s+", " ", match.group(1)).strip(" ,")
        if _skip(name) or name.lower() in seen:
            continue
        seen.add(name.lower())
        kind = (match.group(2) or "").strip().title()
        shares = int(match.group(3).replace(",", ""))
        found.append(Shareholder(name=name, kind=kind, shares=shares))
    return found


def _skip(name: str) -> bool:
    words = name.lower().split()
    if len(name) < 4 or not words:
        return True
    if words[0] in {"name", "details", "type", "offer", "the", "promoter"}:
        return True
    if "weighted" in name.lower() or "acquisition" in name.lower():
        return True
    return False
