"""Check that extracted offer figures agree before they are posted."""

from __future__ import annotations

import re
from decimal import Decimal

UNCONFIRMED = "could not be confirmed, see PDF"
NOT_STATED = "not stated in prospectus"
ISSUE_KEYS = ("fresh", "ofs", "total")
_CRORE = re.compile(r"₹([\d,.]+)\s*crore")
_SHARES = re.compile(r"([\d,]+)\s+(?:equity\s+)?shares")
_PARTIAL = "see the prospectus"


def crore_of(text: str) -> Decimal | None:
    if (text or "").strip().lower() == "none":
        return Decimal(0)
    match = _CRORE.search(text or "")
    return Decimal(match[1].replace(",", "")) if match else None


def shares_of(text: str) -> int | None:
    if (text or "").strip().lower() == "none":
        return 0
    match = _SHARES.search(text or "")
    return int(match[1].replace(",", "")) if match else None


def issue_balance(fields: dict[str, str]) -> bool | None:
    """True when like units add up, False when they contradict, None when they cannot be compared."""
    fresh, ofs, total = (fields.get(key, "") for key in ISSUE_KEYS)
    if not all((fresh, ofs, total)):
        return None
    crores = [crore_of(value) for value in (fresh, ofs, total)]
    if all(value is not None for value in crores):
        return abs(crores[0] + crores[1] - crores[2]) <= Decimal("0.05")
    counts = [shares_of(value) for value in (fresh, ofs, total)]
    if all(value is not None for value in counts):
        return counts[0] + counts[1] == counts[2]
    if fresh == "none" and ofs and ofs == total:
        return True
    if ofs == "none" and fresh and fresh == total:
        return True
    return None


def seller_balance(fields: dict[str, str]) -> bool | None:
    """True when listed seller amounts add up to the offer for sale."""
    ofs = fields.get("ofs", "")
    sellers = fields.get("sellers", "")
    if ofs == "none":
        return sellers in ("", "none")
    if not sellers or sellers == "none":
        return None
    if _PARTIAL in sellers.lower():
        return False
    rows = [part.strip() for part in sellers.split(";") if part.strip()]
    money = ofs.startswith("₹")
    total = crore_of(ofs) if money else shares_of(ofs)
    if total is None:
        return None
    parts = [(crore_of(row) if money else shares_of(row)) for row in rows]
    if not parts or not all(part is not None for part in parts):
        return None
    summed = sum(parts)
    if money:
        return abs(summed - total) <= Decimal("0.05")
    return summed == total


def issue_complete(fields: dict[str, str]) -> bool:
    return (
        all(fields.get(key) for key in ISSUE_KEYS)
        and fields.get("total") != "none"
        and not (fields.get("fresh") == fields.get("ofs") == "none")
    )


def issue_ok(fields: dict[str, str]) -> bool:
    return issue_complete(fields) and issue_balance(fields) is not False


def sellers_incomplete(fields: dict[str, str]) -> bool:
    if fields.get("ofs") in ("", "none", None):
        return False
    sellers = fields.get("sellers", "")
    if not sellers or sellers == "none":
        return True
    return seller_balance(fields) is False


def same_issue(left: dict[str, str], right: dict[str, str]) -> bool:
    return all((left.get(key) or "") == (right.get(key) or "") for key in ISSUE_KEYS)


def settle(fields: dict[str, str]) -> dict[str, str]:
    """Keep a field only when it was read and the figures agree."""
    chosen = dict(fields)
    if issue_balance(chosen) is False:
        for key in ISSUE_KEYS:
            chosen[key] = UNCONFIRMED
    else:
        for key in ISSUE_KEYS:
            if not chosen.get(key):
                chosen[key] = UNCONFIRMED
    if chosen.get("ofs") == "none":
        chosen["sellers"] = "none"
    elif sellers_incomplete(chosen) and seller_balance(chosen) is not False:
        if not chosen.get("sellers"):
            chosen["sellers"] = UNCONFIRMED
    elif seller_balance(chosen) is False and _PARTIAL not in chosen.get("sellers", "").lower():
        chosen["sellers"] = UNCONFIRMED
    if not chosen.get("bankers"):
        chosen["bankers"] = UNCONFIRMED
    return chosen
