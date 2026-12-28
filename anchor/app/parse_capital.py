"""Post-issue market cap from the prospectus capital structure and the upper price band."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Issue
from .numbers import rupees_to_crore

_PRE = re.compile(
    r"paid[- ]up(?:\s+equity)?\s+share\s+capital\s+(?:before|prior\s+to)\s+the\s+(?:issue|offer)",
    re.I,
)
_POST = re.compile(
    r"paid[- ]up(?:\s+equity)?\s+(?:share\s+)?capital\s+after\s+the\s+(?:issue|offer)",
    re.I,
)
_SHARES = re.compile(
    r"(?:up\s*to\s+)?(?:\[(?:\s*[●•\*]?\s*)\]|[●•]|([\d,]+))\s+equity\s+shares",
    re.I,
)
_FRESH = re.compile(
    r"fresh\s+issue(?:\s+of)?\s+(?:up\s*to\s+)?(?:\[(?:\s*[●•\*]?\s*)\]|[●•]|([\d,]+))?\s*(?:equity\s+shares)?",
    re.I,
)
_FRESH_MONEY = re.compile(
    r"fresh\s+issue.{0,220}?aggregating\s+(?:up\s+)?to\s+(?:₹|rs\.?)?\s*([\d,.]+)\s*(million|crores?|lakhs?)",
    re.I,
)
_OFS = re.compile(
    r"offer\s+for\s+sale.{0,80}?(?:up\s*to\s+)?([\d,]+)\s+equity\s+shares",
    re.I,
)
_PRESENT = re.compile(
    r"(?:present|proposed)\s+(?:issue|offer).{0,160}?(?:up\s*to\s+)?([\d,]+)\s+equity\s+shares",
    re.I,
)
_STOP = re.compile(
    r"notes to (?:the )?capital structure|equity share capital history|share capital history|"
    r"history of the equity share capital|classes of shares",
    re.I,
)


@dataclass
class Capital:
    pre_shares: int | None = None
    post_shares: int | None = None
    fresh_shares: int | None = None
    fresh_crore: float | None = None
    ofs_shares: int | None = None


@dataclass
class MarketCap:
    shares: int
    price: float

    @property
    def rupees(self) -> float:
        return self.shares * self.price


def parse_capital(text: str) -> Capital:
    block = _block(text)
    capital = Capital()
    capital.pre_shares = _shares_after(block, _PRE)
    capital.post_shares = _shares_after(block, _POST)
    fresh = _FRESH.search(block)
    if fresh and fresh.group(1):
        capital.fresh_shares = _int(fresh.group(1))
    money = _FRESH_MONEY.search(block)
    if money:
        capital.fresh_crore = rupees_to_crore(float(money.group(1).replace(",", "")), money.group(2).rstrip("s"))
    ofs = _OFS.search(block)
    if ofs:
        capital.ofs_shares = _int(ofs.group(1))
    if capital.fresh_shares is None and capital.ofs_shares is None and "offer for sale" not in block.lower():
        present = _PRESENT.search(block)
        if present:
            capital.fresh_shares = _int(present.group(1))
    return capital


def market_cap(issue: Issue, capital: Capital) -> MarketCap | None:
    """Post-issue shares times the upper band. Offer-for-sale shares are not added."""
    price = issue.price_high
    if price is None or capital.pre_shares is None:
        return None
    fresh, rupee_fresh = _fresh_at_cap(issue, capital, price)
    if fresh is None:
        return None
    computed = capital.pre_shares + fresh
    post = computed
    if capital.post_shares is not None and not rupee_fresh:
        post = capital.post_shares
    elif capital.post_shares == computed:
        post = capital.post_shares
    if post <= 0:
        return None
    return MarketCap(shares=post, price=price)


def _fresh_at_cap(issue: Issue, capital: Capital, price: float) -> tuple[int | None, bool]:
    if capital.fresh_shares:
        return capital.fresh_shares, False
    if issue.fresh.shares:
        return issue.fresh.shares, False
    crore = capital.fresh_crore if capital.fresh_crore is not None else issue.fresh.crore
    if crore:
        return int(crore * 1e7 / price), True
    if capital.ofs_shares or (issue.ofs.stated and not issue.fresh.stated):
        return 0, False
    if capital.post_shares is not None and capital.post_shares == capital.pre_shares:
        return 0, False
    return None, False


def _block(text: str) -> str:
    flat = re.sub(r"\s+", " ", text or "").strip()
    start = re.search(r"capital structure", flat, re.I)
    if start:
        flat = flat[start.start() :]
    stop = _STOP.search(flat)
    if stop:
        flat = flat[: stop.start()]
    return flat


def _shares_after(block: str, heading: re.Pattern) -> int | None:
    found = heading.search(block)
    if not found:
        return None
    window = block[found.end() : found.end() + 220]
    match = _SHARES.search(window)
    if not match or not match.group(1):
        return None
    return _int(match.group(1))


def _int(value: str) -> int:
    return int(value.replace(",", ""))
