"""Read the selling-shareholder annexure when the cover list does not add up."""

from __future__ import annotations

import io
import logging
import re

from rhpbot.reconcile import shares_of

_SPACE = re.compile(r"\s+")
_MONTH = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
)
_ROW = re.compile(
    rf"(?<![A-Za-z])([A-Za-z0-9][A-Za-z0-9&.,'’()\-/ ]{{1,90}}?)\s+"
    rf"(?:{_MONTH})\s+\d{{1,2}},\s+\d{{4}}"
    rf"(?:\s+(?:NA|N\.A\.|(?:{_MONTH})\s+\d{{1,2}},\s+\d{{4}}))?"
    rf"\s+([\d,]{{3,}})\b",
    re.I,
)
_SHARE_ROW = re.compile(
    r"([A-Za-z0-9(][A-Za-z0-9&.,'’()\-/ ]{1,90}?)\s+"
    r"(?:(?:Promoter Group|Promoter|Corporate|Individual|Investors?|Other)\s+)?"
    r"Selling Shareholders?\s+"
    r"(?:Up to\s+)?([\d,]+)\s+Equity Shares",
    re.I,
)
_SKIP_NAMES = {
    "name of the selling shareholder",
    "name of the selling shareholders",
    "selling shareholder",
    "selling shareholders",
    "promoters",
    "investors",
    "others",
    "other selling shareholders",
}


def annexure_text(data: bytes) -> str:
    """The selling-shareholder annexure, usually at the back of the full prospectus."""
    try:
        from pypdf import PdfReader
        logging.getLogger("pypdf").setLevel(logging.ERROR)
        if b"%PDF" not in (data or b"")[:1024]:
            return ""
        reader = PdfReader(io.BytesIO(data))
    except Exception:
        return ""
    pages = reader.pages
    order = list(range(len(pages) - 1, -1, -1))
    start = -1
    for index in order:
        try:
            text = pages[index].extract_text() or ""
        except Exception:
            continue
        if re.search(r"\bANNEXURE\s+A\b", text, re.I) and re.search(r"selling shareholders?", text, re.I):
            start = index
            break
    if start < 0:
        return ""
    parts = []
    for index in range(start, min(len(pages), start + 20)):
        try:
            text = pages[index].extract_text() or ""
        except Exception:
            break
        cut = re.search(r"\bANNEXURE\s+B\b", text, re.I)
        if index > start and cut:
            parts.append(text[:cut.start()])
            break
        parts.append(_clean_page(text))
    return "\n".join(parts)


def _clean_page(text: str) -> str:
    """Drop the printed page number so it is not read as a share count."""
    lines = []
    for line in (text or "").splitlines():
        if re.fullmatch(r"\d{1,3}", line.strip()):
            continue
        lines.append(line)
    cleaned = "\n".join(lines)
    return re.sub(r"^\s*\d{1,3}\s+", "", cleaned)


def annexure_sellers(text: str, ofs: str) -> list[str]:
    """Use the annexure only when its share counts add up to the offer for sale."""
    wanted = shares_of(ofs)
    if not text or not wanted:
        return []
    repaired = re.sub(r"(?<=\d,)\s+(?=\d{2,3}\b)", "", text)
    repaired = re.sub(r"\bSelling\s+(?=Up to\s+[\d,]+)", "Selling Shareholder ", repaired, flags=re.I)
    for rows in (_share_rows(repaired), _annexure_rows(repaired)):
        if rows and _share_sum(rows) == wanted:
            return rows
    return []


def _share_rows(text: str) -> list[str]:
    found = []
    seen = set()
    flat = _SPACE.sub(" ", text or "")
    for match in _SHARE_ROW.finditer(flat):
        name = _annex_name(match[1])
        key = name.lower()
        if (
            not name
            or key in seen
            or key in _SKIP_NAMES
            or "annexure" in key
            or "equity share" in key
            or "offered" in key
        ):
            continue
        seen.add(key)
        found.append(f"{name} (up to {match[2]} shares)")
    return found


def _annexure_rows(text: str) -> list[str]:
    found = []
    seen = set()
    flat = _SPACE.sub(" ", text or "")
    cut = re.search(r"\bANNEXURE\s+B\b", flat, re.I)
    if cut:
        flat = flat[:cut.start()]
    for match in _ROW.finditer(flat):
        name = _annex_name(match[1])
        shares = match[2]
        key = name.lower()
        if (
            not name
            or key in seen
            or key in _SKIP_NAMES
            or "annexure" in key
            or "equity share" in key
            or "consent letter" in key
            or "offered shares" in key
            or "equity shares" in key
        ):
            continue
        seen.add(key)
        found.append(f"{name} (up to {shares} shares)")
    return found


def _annex_name(raw: str) -> str:
    name = _SPACE.sub(" ", raw or "").strip(" ,;:-")
    name = re.sub(
        r"^.*(?:\d+\.\d+|\[●\]\s*million|\bmillion\b|\beach\b|Offered(?: Shares#?)?|Selling Shareholders?)\s+",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"^(?:Promoters?|Investors?|Others|Other(?: Selling)? Shareholders?)\s+", "", name, flags=re.I)
    name = re.sub(r"^(?:\(\d{1,2}\)|\d{1,2}\))\s*", "", name)
    name = re.sub(
        r"\s+(?:Promoter Group|Promoter|Corporate|Individual|Investors?|Other)$",
        "",
        name,
        flags=re.I,
    )
    return name.strip(" ,;:-")


def _share_sum(rows: list[str]) -> int:
    total = 0
    for row in rows:
        count = shares_of(row)
        if count is None:
            return -1
        total += count
    return total
