"""The PDF is the anchor list. The trailing note is the company, time, offer, anchor size, and market cap."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from .models import Issue
from .numbers import crore, indian
from .parse_anchor import AnchorBook
from .parse_capital import MarketCap

IST = timezone(timedelta(hours=5, minutes=30))


def format_messages(
    issue: Issue,
    book: AnchorBook,
    published: datetime | None = None,
    size: tuple[int | None, int | None, float | None] | None = None,
    mcap: MarketCap | None = None,
) -> list[str]:
    return [trailing_message(issue, book, published, size, mcap)]


def trailing_message(
    issue: Issue,
    book: AnchorBook,
    published: datetime | None = None,
    size: tuple[int | None, int | None, float | None] | None = None,
    mcap: MarketCap | None = None,
) -> str:
    shares, amount, anchor_price = size or (None, None, None)
    price = anchor_price or book.price or issue.price_high
    lines = [issue.company]
    lines.append(_when(published))
    lines.append("")
    lines.append("Offer")
    lines.append(_offer_line(issue, price))
    if issue.fresh.stated:
        lines.append(_leg_line("Fresh issue", issue.fresh, price))
    if issue.ofs.stated:
        lines.append(_leg_line("Offer for sale", issue.ofs, price))
    if issue.open_date and issue.close_date:
        lines.append(f"Issue window: {_day(issue.open_date)} to {_day(issue.close_date)}")
    if issue.price_low is not None and issue.price_high is not None:
        if issue.price_low == issue.price_high:
            lines.append(f"Price band: ₹{_num(issue.price_high)}")
        else:
            lines.append(f"Price band: ₹{_num(issue.price_low)} to ₹{_num(issue.price_high)}")
    lines.append("")
    size_line = _anchor_size(shares, amount, price)
    if size_line:
        lines.append(size_line)
    lines.append(_market_cap(mcap))
    return "\n".join(lines)


def bootstrap_message(count: int) -> str:
    return (
        "Anchor watch is on.\n"
        f"NSE and BSE already have anchor books out for {count} "
        f"{'issue' if count == 1 else 'issues'}. Those were not sent again.\n"
        "When a new anchor book is published, this chat gets the PDF and then a short note."
    )


def plain(html: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", html, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&#39;", "'")


def _when(published: datetime | None) -> str:
    moment = published or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(IST)
    clock = local.strftime("%I:%M %p").lstrip("0")
    label = "Published" if published else "Seen"
    return f"{label}: {_day(local.date())}, {clock} IST"


def _offer_line(issue: Issue, price: float | None) -> str:
    total = _leg_crore(issue.fresh, price) + _leg_crore(issue.ofs, price)
    if total <= 0 and issue.offer_shares and price:
        total = issue.offer_shares * price / 1e7
        return f"{crore(total)} for {indian(issue.offer_shares)} shares at ₹{_num(price)}"
    if total <= 0 and issue.size_text:
        return issue.size_text
    if total <= 0:
        return "Size not stated as a rupee amount on the exchange page."
    if price and (issue.fresh.shares or issue.ofs.shares) and not (issue.fresh.crore and issue.ofs.crore):
        return f"{crore(total)} at ₹{_num(price)}"
    return crore(total)


def _leg_line(label: str, leg, price: float | None) -> str:
    if leg.crore is not None and leg.shares:
        return f"{label}: {indian(leg.shares)} shares · {crore(leg.crore)}"
    if leg.crore is not None:
        return f"{label}: {crore(leg.crore)}"
    if leg.shares and price:
        return f"{label}: {indian(leg.shares)} shares · {crore(leg.shares * price / 1e7)} at ₹{_num(price)}"
    if leg.shares:
        return f"{label}: {indian(leg.shares)} shares"
    return f"{label}: nil"


def _leg_crore(leg, price: float | None) -> float:
    if leg.crore is not None:
        return leg.crore
    if leg.shares and price:
        return leg.shares * price / 1e7
    return 0.0


def _market_cap(mcap: MarketCap | None) -> str:
    if mcap:
        return f"Post-issue market cap: {crore(mcap.rupees / 1e7)}"
    return "Post-issue market cap: could not be read from the prospectus"


def _anchor_size(shares: int | None, amount: int | None, price: float | None) -> str:
    if amount:
        return f"Anchor size: {crore(amount / 1e7)}"
    if shares and price:
        return f"Anchor size: {crore(shares * price / 1e7)}"
    return ""


def _day(value) -> str:
    return f"{value.day} {value.strftime('%b %Y')}"


def _num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")
