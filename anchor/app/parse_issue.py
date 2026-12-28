"""Fresh issue and offer-for-sale figures from an exchange issue-size sentence."""

from __future__ import annotations

import re
from datetime import date, datetime

from .models import MoneyLeg
from .numbers import rupees_to_crore

_SHARES = re.compile(r"up\s*to\s+([\d,]+)\s+equity shares", re.I)
_MONEY = re.compile(
    r"up\s*to\s+(?:₹|rs\.?)?\s*([\d,.]+)\s*(million|crore|cr|lakh)\b",
    re.I,
)
_OFS = re.compile(r"offer\s+(?:for|of)\s+sale", re.I)
_ANCHOR = re.compile(
    r"anchor\s+(?:allocation|investor)(?:\s+portion)?\s+(?:of\s+)?([\d,]+)\s+equity\s+shares",
    re.I,
)


def parse_structure(text: str) -> tuple[MoneyLeg, MoneyLeg]:
    cleaned = _clean(text)
    found = _OFS.search(cleaned)
    if not found:
        return _leg(cleaned), MoneyLeg()
    ofs_zone = cleaned[found.end() :]
    ofs_zone = re.split(r"\(|\bincluding\b", ofs_zone, maxsplit=1, flags=re.I)[0]
    return _leg(cleaned[: found.start()]), _leg(ofs_zone)


def parse_band(text: str) -> tuple[float | None, float | None]:
    raw = _clean(text)
    nums = [
        float(item.replace(",", ""))
        for item in re.findall(r"(?:₹|rs\.?|re\.?)\s*([\d,]+(?:\.\d+)?)", raw, re.I)
    ]
    if not nums:
        nums = [float(item.replace(",", "")) for item in re.findall(r"[\d,]+(?:\.\d+)?", raw)]
    if len(nums) >= 2:
        return min(nums[0], nums[1]), max(nums[0], nums[1])
    if len(nums) == 1:
        return nums[0], nums[0]
    return None, None


def parse_anchor_shares(text: str) -> int | None:
    """The anchor portion stated in the exchange issue-size sentence."""
    match = _ANCHOR.search(_clean(text))
    if not match:
        return None
    digits = match.group(1).replace(",", "")
    return int(digits) if digits.isdigit() else None


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    if "T" in text:
        text = text.split("T", 1)[0]
    for fmt in ("%d-%b-%Y", "%d-%B-%Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_period(text: str) -> tuple[date | None, date | None]:
    match = re.search(
        r"(\d{1,2}-[A-Za-z]{3,9}-\d{4})\s*(?:to|-)\s*(\d{1,2}-[A-Za-z]{3,9}-\d{4})",
        text or "",
        re.I,
    )
    if not match:
        return None, None
    return parse_date(match.group(1)), parse_date(match.group(2))


def company_key(name: str) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", (name or "").lower())
    text = re.sub(r"\b(limited|ltd|private|pvt|company|co|the)\b", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def clean_value(value) -> str:
    if value is None:
        return ""
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = text.replace("\xa0", " ").strip().strip('"').strip()
    return re.sub(r"\s+", " ", text)


def _leg(zone: str) -> MoneyLeg:
    leg = MoneyLeg()
    money = _MONEY.search(zone)
    shares = _SHARES.search(zone)
    if money:
        leg.crore = rupees_to_crore(float(money.group(1).replace(",", "")), money.group(2))
    if shares:
        leg.shares = int(shares.group(1).replace(",", ""))
    return leg


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()
