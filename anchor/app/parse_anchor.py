"""Read an anchor-allocation letter PDF into one row per investor.

Exchange letters are multi-column. pypdf's plain text mixes those columns, so
rows are rebuilt from the position of each text fragment.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

_DATA_LINE = re.compile(
    r"^\s*(?P<name>.*?)\s*(?P<shares>\d[\d,]*)\s+"
    r"(?P<pct>\d{1,3}(?:\.\d+)?)\s*%\s+"
    r"(?:(?P<price>\d[\d,]*(?:\.\d+)?)\s+)?"
    r"(?P<amount>\d[\d,]*)\s*$"
)
_HEADER = re.compile(
    r"(?i)name of (?:the )?anchor|"
    r"%\s*of anchor|no\.?\s*of equity shares"
)
_STOP = re.compile(
    r"(?i)out of the total allocation|there is no allocation|"
    r"scheme-wise details|set forth below are the scheme"
)
# Column titles repeat on each page and sit just above the first row.
_COLUMN = re.compile(
    r"(?i)\b(equity share|allocation price|shares allocated|investor portion|"
    r"bid price|₹ per|allocated at|portion \(₹\))\b"
)
_NOISE = re.compile(
    r"(?i)\b(dear sir|registered office|thanking you|yours faithfully|"
    r"proposed initial|red herring prospectus|cin\s*:|e-?mail)\b"
)


@dataclass(frozen=True)
class AnchorInvestor:
    name: str
    shares: int
    percent: float
    price: float | None
    amount: int


@dataclass(frozen=True)
class AnchorBook:
    investors: list[AnchorInvestor]

    @property
    def shares(self) -> int:
        return sum(row.shares for row in self.investors)

    @property
    def amount(self) -> int:
        return sum(row.amount for row in self.investors)

    @property
    def price(self) -> float | None:
        prices = [row.price for row in self.investors if row.price]
        if not prices:
            return None
        return max(set(prices), key=prices.count)


def stated_size(data: bytes, book: AnchorBook, fallback_price: float | None) -> tuple[int | None, int | None, float | None]:
    """The letter's own total. A broken table must not become the anchor size."""
    text = _all_text(data)
    shares = _stated_shares(text)
    price = book.price or _stated_price(text) or fallback_price
    if shares is None and _book_adds_up(book):
        shares = book.shares
    amount = None
    if shares and price:
        amount = int(round(shares * price))
    elif _book_adds_up(book):
        shares = book.shares
        amount = book.amount
        price = book.price or price
    return shares, amount, price


def parse_anchor_pdf(data: bytes) -> AnchorBook:
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    investors: list[AnchorInvestor] = []
    for page in reader.pages:
        rows, stopped = _parse_page(page)
        investors.extend(rows)
        if stopped:
            break
    return AnchorBook(investors)


def anchor_price_from_prose(text: str) -> float | None:
    match = re.search(
        r"allocation price of\s*(?:₹|Rs\.?)?\s*([\d,]+(?:\.\d+)?)",
        text,
        re.I,
    )
    if not match:
        return None
    return _number(match.group(1))


def bankers_from_prose(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    match = re.search(
        r"in consultation with\s+"
        r"(?:the Book Running Lead Managers? to the Offer,\s*namely,\s+)?"
        r"(.+?)\s*"
        r"(?:\(\s*[\"“']?Book Running|\(\s*collectively)",
        flat,
        re.I,
    )
    if not match:
        return []
    return split_bankers(match.group(1))


def split_bankers(raw: str) -> list[str]:
    """NSE prints a clean list. BSE joins each manager to its address with '^' and '#'."""
    text = re.sub(r"\s+", " ", raw or "").strip()
    if not text:
        return []
    if "^" in text or "#" in text:
        names = []
        for chunk in text.split("#"):
            name = re.sub(r"\s+", " ", chunk.split("^")[0]).strip(" ,;")
            if name:
                names.append(name)
        return names
    text = re.sub(r"(?i)\s*\([^)]*book running[^)]*\)", "", text)
    parts = re.split(r"\s*,\s*|\s*;\s*|\s+\band\b\s+", text)
    return [part.strip(" ,;") for part in parts if len(part.strip(" ,;")) > 2]


def _parse_page(page) -> tuple[list[AnchorInvestor], bool]:
    lines = _lines(page)
    header_at = next((i for i, line in enumerate(lines) if _HEADER.search(line.text)), None)
    if header_at is None:
        return [], False
    body = lines[header_at + 1 :]
    stop_at = next((i for i, line in enumerate(body) if _STOP.search(line.text)), None)
    stopped = stop_at is not None
    if stop_at is not None:
        body = body[:stop_at]

    data_at = [i for i, line in enumerate(body) if _match_data(line.text)]
    if not data_at:
        return [], stopped

    parsed = [(i, _match_data(body[i].text)) for i in data_at]
    names = {i: _strip_serial(match.group("name")) for i, match in parsed}

    def take_gap(start: int, end: int, above_y: float | None, below_y: float | None, below_name: str):
        kept: list[tuple[str, float]] = []
        for line in body[start:end]:
            text = _clean(line.text)
            if (
                not text
                or _HEADER.search(text)
                or _COLUMN.search(text)
                or _NOISE.search(text)
                or _numeric_only(text)
                or len(text) > 140
            ):
                continue
            kept.append((text, line.y))
        suffixes: list[str] = []
        prefixes: list[str] = []
        if above_y is None:
            # Top of a page: only a name opening that sits on the first row.
            if below_y is not None:
                for text, y in kept:
                    gap = y - below_y
                    if 0 <= gap <= 18 and _opens_next_name(text, below_name, gap):
                        prefixes.append(text)
            return suffixes, prefixes
        # Wrapped lines under the upper row stay with it. A trailing run that
        # opens the next investor (often ending in "A/C" or "-") goes downward.
        prefix_from = len(kept)
        for index in range(len(kept) - 1, -1, -1):
            text, y = kept[index]
            if _opens_next_name(text, below_name, abs(below_y - y) if below_y is not None else 999):
                prefix_from = index
            else:
                break
        suffixes = [text for text, _y in kept[:prefix_from]]
        prefixes = [text for text, _y in kept[prefix_from:]]
        return suffixes, prefixes

    for n, (i, match) in enumerate(parsed):
        prev_i = parsed[n - 1][0] if n else -1
        next_i = parsed[n + 1][0] if n + 1 < len(parsed) else len(body)
        above_y = body[prev_i].y if n else None
        below_y = body[i].y
        # A 100% line is the total, not an investor with a wrapped name.
        below_name = "Total" if float(match.group("pct")) >= 99.5 else names[i]
        # Fragments sitting between the previous investor and this one.
        suffixes, prefixes = take_gap(prev_i + 1, i, above_y, below_y, below_name)
        if n:
            names[prev_i] = _join(names[prev_i], suffixes)
        names[i] = _join(prefixes, names[i])
        if n + 1 == len(parsed):
            # Fragments just under the last row finish that name. The total and
            # the closing paragraph sit further down the page.
            close = []
            for line in body[i + 1 : next_i]:
                if body[i].y - line.y > 22:
                    break
                text = _clean(line.text)
                if (
                    not text
                    or _numeric_only(text)
                    or _HEADER.search(text)
                    or _COLUMN.search(text)
                    or len(text) > 140
                ):
                    continue
                close.append(text)
            names[i] = _join(names[i], close)

    rows: list[AnchorInvestor] = []
    for i, match in parsed:
        name = _clean(names[i])
        percent = float(match.group("pct"))
        if not name or percent >= 99.5:
            continue
        price = _number(match.group("price")) if match.group("price") else None
        rows.append(
            AnchorInvestor(
                name=name,
                shares=int(_number(match.group("shares"))),
                percent=percent,
                price=price,
                amount=int(_number(match.group("amount"))),
            )
        )
    return rows, stopped


@dataclass
class _Line:
    y: float
    text: str


def _all_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _stated_shares(text: str) -> int | None:
    before = [_whole(match.group(1)) for match in re.finditer(r"([\d,]{5,})\s*100(?:\.0+)?\s*%", text)]
    before = [value for value in before if value]
    if before:
        return max(before)
    after = [_whole(match.group(1)) for match in re.finditer(r"100(?:\.0+)?\s*%\s*([\d,]{5,})", text)]
    after = [value for value in after if value]
    if after:
        return min(after)
    for pattern in (
        r"total allocation of\s*([\d,]+)",
        r"allocation of\s*([\d,]+)\s+(?:Equity|Equrty|Equrf)",
    ):
        match = re.search(pattern, text, re.I)
        if match:
            value = _whole(match.group(1))
            if value:
                return value
    return None


def _stated_price(text: str) -> float | None:
    match = re.search(r"allocation price of\D{0,8}(\d{2,5})", text, re.I)
    if not match:
        return None
    return float(match.group(1))


def _whole(raw: str) -> int | None:
    digits = raw.replace(",", "")
    if not digits.isdigit():
        return None
    return int(digits)


def _book_adds_up(book: AnchorBook) -> bool:
    if not book.investors or not book.shares or not book.amount or not book.price:
        return False
    percent = sum(row.percent for row in book.investors)
    if not 98 <= percent <= 102:
        return False
    return abs(book.shares * book.price - book.amount) <= book.shares


def _visual(cm, tm) -> tuple[float, float]:
    """Text position on the page. Some letters are drawn through a flipped matrix."""
    x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
    y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
    return x, y


def _lines(page) -> list[_Line]:
    items: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, _font, _size):
        chunk = re.sub(r"\s+", " ", text or "").strip()
        if chunk:
            x, y = _visual(cm, tm)
            items.append((y, x, chunk))

    page.extract_text(visitor_text=visit)
    # Larger y is higher on the page. Walk top to bottom, and left to right.
    items.sort(key=lambda item: (-item[0], item[1]))
    lines: list[list] = []
    for y, x, chunk in items:
        if lines and abs(lines[-1][0] - y) <= 2.0:
            lines[-1][1].append((x, chunk))
        else:
            lines.append([y, [(x, chunk)]])
    output = []
    for y, chunks in lines:
        chunks.sort(key=lambda item: item[0])
        output.append(_Line(y, _clean(" ".join(chunk for _x, chunk in chunks))))
    return output


def _match_data(text: str):
    return _DATA_LINE.match(_clean(text))


def _opens_next_name(text: str, below_name: str, dist_below: float) -> bool:
    """True when this fragment is the start of the investor on the next row."""
    if re.search(r"(?i)(?:a/c\.?|&|-)$", text.strip()):
        return True
    below = below_name.strip()
    incomplete = (not below) or below.startswith(("-", "&"))
    return incomplete and dist_below <= 16


def _strip_serial(name: str) -> str:
    name = _clean(name)
    name = re.sub(r"^\d{1,3}\s*[\.\)]\s*", "", name)
    name = re.sub(r"^\d{1,3}\s+", "", name)
    if re.fullmatch(r"\d{1,3}", name):
        return ""
    return name.strip()


def _join(*parts) -> str:
    words: list[str] = []
    for part in parts:
        if isinstance(part, list):
            words.extend(piece for piece in part if piece)
        elif part:
            words.append(part)
    return _clean(" ".join(words))


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _numeric_only(text: str) -> bool:
    """Totals are digits and commas. A lone scheme number such as '7' is part of a name."""
    stripped = text.strip()
    if re.fullmatch(r"\d{1,4}", stripped):
        return False
    return re.fullmatch(r"[\d,.\s%₹Rs/-]+", stripped) is not None


def _number(value: str) -> float:
    return float(value.replace(",", "").replace("₹", "").strip())
