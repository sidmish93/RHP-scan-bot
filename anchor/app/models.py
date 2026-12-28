from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path


@dataclass
class MoneyLeg:
    """One side of an offer, as the exchange stated it."""

    shares: int | None = None
    crore: float | None = None

    @property
    def stated(self) -> bool:
        return self.shares is not None or self.crore is not None


@dataclass
class Shareholder:
    name: str
    kind: str = ""
    shares: int | None = None


@dataclass
class Issue:
    company: str
    company_key: str
    symbol: str | None = None
    board: str = "Mainboard"
    exchanges: str = "NSE"
    open_date: date | None = None
    close_date: date | None = None
    listing_date: date | None = None
    anchor_shares: int | None = None
    price_low: float | None = None
    price_high: float | None = None
    face_value: float | None = None
    fresh: MoneyLeg = field(default_factory=MoneyLeg)
    ofs: MoneyLeg = field(default_factory=MoneyLeg)
    offer_shares: int | None = None
    bankers: list[str] = field(default_factory=list)
    anchor_url: str | None = None
    anchor_exchange: str | None = None
    anchor_urls: dict[str, str] = field(default_factory=dict)
    rhp_url: str | None = None
    size_text: str = ""


@dataclass
class Outgoing:
    messages: list[str]
    pdf_path: Path | None = None
    filename: str | None = None
    anchor_url: str = ""
    company: str = ""
    symbol: str | None = None
    company_key: str = ""
