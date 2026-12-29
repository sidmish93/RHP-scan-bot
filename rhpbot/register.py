"""Match cover banker names to the saved SEBI registers."""

from __future__ import annotations

import os
import re

from rhpbot.reconcile import UNCONFIRMED

_DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
_SPACE = re.compile(r"\s+")
_BANKERS: list[str] | None = None
_REGISTRARS: list[str] | None = None
_BANKER_KEYS: dict[str, str] | None = None
_REGISTRAR_KEYS: set[str] | None = None


def _load(name: str) -> list[str]:
    path = os.path.join(_DATA, name)
    try:
        with open(path, encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]
    except OSError:
        return []


def _keys(names: list[str]) -> dict[str, str]:
    found = {}
    for name in names:
        found[_norm(name)] = name
        former = re.search(r"\((?:formerly|formaly|formerly known as)\s+(?:known as\s+)?([^)]+)\)", name, re.I)
        if former:
            found[_norm(former[1])] = name
        bare = re.sub(r"\([^)]*\)", " ", name)
        found[_norm(bare)] = name
    return found


def _norm(name: str) -> str:
    text = (name or "").upper()
    text = text.replace("&", " AND ")
    text = re.sub(r"\bPVT\.?\b", "PRIVATE", text)
    text = re.sub(r"\bLTD\.?\b", "LIMITED", text)
    text = re.sub(r"\bCO\.?\b", "COMPANY", text)
    text = re.sub(r"[^A-Z0-9]+", " ", text)
    text = text.replace(" J P ", " JP ")
    return _SPACE.sub(" ", text).strip()


def _ensure() -> None:
    global _BANKERS, _REGISTRARS, _BANKER_KEYS, _REGISTRAR_KEYS
    if _BANKER_KEYS is not None:
        return
    _BANKERS = _load("merchant_bankers.txt")
    _REGISTRARS = _load("registrars.txt")
    _BANKER_KEYS = _keys(_BANKERS)
    _REGISTRAR_KEYS = set(_keys(_REGISTRARS))


def match_banker(name: str) -> str:
    _ensure()
    key = _norm(name)
    if not key or not _BANKER_KEYS:
        return ""
    if key in _BANKER_KEYS:
        return _BANKER_KEYS[key]
    # Prospectus names sometimes keep a trailing India or drop Private.
    for registered, original in _BANKER_KEYS.items():
        if key == registered:
            return original
        if len(key) >= 12 and (key in registered or registered in key):
            return original
    return ""


def is_registrar(name: str) -> bool:
    _ensure()
    key = _norm(name)
    if not key or not _REGISTRAR_KEYS:
        return False
    if key in _REGISTRAR_KEYS:
        return True
    return any(len(key) >= 12 and (key in registered or registered in key) for registered in _REGISTRAR_KEYS)


def confirm_bankers(raw: str) -> str:
    """Keep names that are on the merchant-banker register. Drop registrars."""
    names = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if not names:
        return ""
    _ensure()
    if not _BANKER_KEYS:
        return raw
    kept = []
    unmatched = []
    for name in names:
        if is_registrar(name):
            continue
        if match_banker(name):
            if name not in kept:
                kept.append(name)
        else:
            unmatched.append(name)
    if kept:
        return ", ".join(kept)
    if unmatched:
        return UNCONFIRMED
    return UNCONFIRMED
