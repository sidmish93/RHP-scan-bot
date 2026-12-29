"""A second offer-table reader. Columns are named from their headers."""

from __future__ import annotations

import io
import logging
import re

from rhpbot.summary import _ISSUE_KEYS, _SIZE, _repair_issue, _size_text, _unit_hint

_SPACE = re.compile(r"\s+")


def named_issue(text: str) -> dict[str, str]:
    """Assign size cells by the printed column names, not by a guessed order."""
    collapsed = _SPACE.sub(" ", text or "").strip()
    collapsed = _repair_issue(collapsed.replace("ﬀ", "ff"))
    upper = collapsed.upper()
    begin = -1
    for marker in (
        "DETAILS OF THE OFFER TO THE PUBLIC",
        "DETAILS OF OFFER TO THE PUBLIC",
        "DETAILS OF THE ISSUE TO THE PUBLIC",
        "DETAILS OF THE OFFER",
        "DETAILS OF THE ISSUE",
        "DETAILS OF ISSUE",
        "FRESH ISSUE SIZE",
        "OFFER FOR SALE SIZE",
    ):
        at = upper.find(marker)
        if at >= 0:
            begin = at
            break
    if begin < 0:
        return {}
    block = collapsed[begin:begin + 1800]
    stop = re.search(
        r"\b(?:The|This) (?:Issue|Offer) is (?:being )?made\b"
        r"|\bDetails of (?:the )?(?:offer for sale|(?:promoter )?selling shareholders?)\b",
        block, re.I,
    )
    if stop:
        block = block[:stop.start()]
    header_end = re.search(r"\beligibi?li?ty\b", block[:400], re.I)
    header = block[:header_end.start()] if header_end else block[:240]
    data = block[header_end.end():] if header_end else block
    columns = _header_columns(header)
    if not columns:
        return {}
    matches = list(_SIZE.finditer(data))
    unit = _unit_hint(data)
    cells = [_size_text(match, unit) for match in matches]
    fields = {key: "" for key in _ISSUE_KEYS}
    if columns == ["ofs", "total"] and cells:
        fields["fresh"] = "none"
        fields["ofs"] = cells[0]
        fields["total"] = cells[1] if len(cells) > 1 else cells[0]
    elif columns == ["fresh", "total"] and cells:
        fields["fresh"] = cells[0]
        fields["ofs"] = "none"
        fields["total"] = cells[1] if len(cells) > 1 else cells[0]
    elif columns == ["fresh", "ofs", "total"] and len(cells) >= 3:
        fields["fresh"], fields["ofs"], fields["total"] = cells[:3]
    elif columns == ["fresh", "ofs", "total"] and len(cells) == 2 and "none" in cells:
        fields["fresh"], fields["ofs"] = cells
        fields["total"] = cells[0] if cells[1] == "none" else cells[1]
    else:
        return {}
    if fields.get("ofs") == "none" and fields.get("fresh") and not fields.get("total"):
        fields["total"] = fields["fresh"]
    if fields.get("fresh") == "none" and fields.get("ofs") and not fields.get("total"):
        fields["total"] = fields["ofs"]
    return {key: value for key, value in fields.items() if value}


def _header_columns(header: str) -> list[str]:
    upper = header.upper()
    fresh = re.search(r"\bFRESH\s+(?:ISSUE|OFFER)\b", upper)
    sale = re.search(r"\bOFFER\s+FOR\s+SALE\b", upper)
    total = re.search(r"\bTOTAL\s+(?:ISSUE|OFFER)(?:\s+SIZE)?\b", upper)
    named = []
    for key, match in (("fresh", fresh), ("ofs", sale), ("total", total)):
        if match:
            named.append((match.start(), key))
    named.sort()
    return [key for _, key in named]


def layout_issue(data: bytes) -> dict[str, str]:
    """Read the cover table by column position. A failure returns no fields."""
    try:
        from pypdf import PdfReader
        logging.getLogger("pypdf").setLevel(logging.ERROR)
    except Exception:
        return {}
    if b"%PDF" not in (data or b"")[:1024]:
        return {}
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception:
        return {}
    bits: list[tuple[int, float, float, str]] = []
    try:
        for index, page in enumerate(reader.pages[:3]):
            def visit(text, cm, tm, font, size, page_index=index):
                if text and str(text).strip():
                    bits.append((page_index, float(tm[4]), float(tm[5]), str(text).strip()))

            page.extract_text(visitor_text=visit)
    except Exception:
        return {}
    return _issue_from_bits(bits)


def _issue_from_bits(bits: list[tuple[int, float, float, str]]) -> dict[str, str]:
    header = _header_bits(bits)
    if not header:
        return {}
    page, header_y, columns, eligibility_x = header
    buckets = {key: [] for key in columns}
    floor = header_y - 160
    for page_index, x, y, text in bits:
        if page_index != page or y >= header_y - 4 or y < floor:
            continue
        if eligibility_x and x >= eligibility_x - 8:
            continue
        key = _nearest(x, columns)
        if key:
            buckets[key].append((y, x, text))
    fields = {}
    unit_hint = "million"
    for key, pieces in buckets.items():
        pieces.sort(key=lambda item: (-item[0], item[1]))
        column = _repair_issue(_SPACE.sub(" ", " ".join(part[2] for part in pieces)))
        if re.search(r"\b(?:not applicable|n\.a\.|nil)\b", column, re.I) and not _SIZE.search(column):
            fields[key] = "none"
            continue
        match = _SIZE.search(column)
        if not match:
            continue
        unit_hint = _unit_hint(column) or unit_hint
        fields[key] = _size_text(match, unit_hint)
    if "fresh" not in fields and "ofs" in fields:
        fields["fresh"] = "none"
    if "ofs" not in fields and "fresh" in fields:
        fields["ofs"] = "none"
    if fields.get("fresh") and fields.get("ofs") and not fields.get("total"):
        if fields["fresh"] == "none":
            fields["total"] = fields["ofs"]
        elif fields["ofs"] == "none":
            fields["total"] = fields["fresh"]
    if not all(fields.get(key) for key in _ISSUE_KEYS):
        return {}
    return fields


def _header_bits(bits: list[tuple[int, float, float, str]]):
    rows: dict[tuple[int, int], list[tuple[float, float, str]]] = {}
    for page, x, y, text in bits:
        rows.setdefault((page, int(round(y / 6.0))), []).append((x, y, text))
    for (page, _), pieces in rows.items():
        line = " ".join(text for _, _, text in sorted(pieces)).upper()
        if "FRESH" not in line and "OFFER FOR SALE" not in line and "OFFER" not in line:
            continue
        if "TOTAL" not in line and "OFFER SIZE" not in line and "ISSUE SIZE" not in line:
            continue
        columns = {}
        eligibility_x = 0.0
        header_y = max(y for _, y, _ in pieces)
        joined = sorted(pieces)
        blob = " ".join(text for _, _, text in joined).upper()
        if "FRESH" in blob:
            columns["fresh"] = _anchor(joined, ("FRESH", "ISSUE"))
        if "OFFER" in blob and "SALE" in blob:
            columns["ofs"] = _anchor(joined, ("OFFER", "SALE", "FOR"))
        if "TOTAL" in blob:
            columns["total"] = _anchor(joined, ("TOTAL", "SIZE"))
        if "ELIGIB" in blob:
            eligibility_x = _anchor(joined, ("ELIGIB",))
        columns = {key: value for key, value in columns.items() if value}
        if len(columns) >= 2:
            return page, header_y, columns, eligibility_x
    # Headers are often split across two close lines: FRESH / ISSUE.
    return _split_header(bits)


def _split_header(bits: list[tuple[int, float, float, str]]):
    by_page: dict[int, list[tuple[float, float, str]]] = {}
    for page, x, y, text in bits:
        by_page.setdefault(page, []).append((x, y, text))
    for page, pieces in by_page.items():
        window = [item for item in pieces if item[2].upper() in {
            "FRESH", "ISSUE", "ISSUE^", "OFFER", "FOR", "SALE", "TOTAL", "SIZE", "SIZE^",
            "ELIGIBILITY", "AND", "SHARE", "RESERVATION", "TYPE",
        } or item[2].upper().startswith("ELIGIB")]
        if len(window) < 3:
            continue
        top = max(y for _, y, _ in window)
        band = [item for item in window if top - 20 <= item[1] <= top + 2]
        blob = " ".join(text for _, _, text in sorted(band)).upper()
        if "TOTAL" not in blob:
            continue
        columns = {}
        if "FRESH" in blob:
            columns["fresh"] = _anchor(band, ("FRESH",))
        if "SALE" in blob:
            columns["ofs"] = _anchor(band, ("SALE", "OFFER"))
        if "TOTAL" in blob:
            columns["total"] = _anchor(band, ("TOTAL",))
        eligibility_x = _anchor(band, ("ELIGIB",)) if "ELIGIB" in blob else 0.0
        columns = {key: value for key, value in columns.items() if value}
        if len(columns) >= 2:
            return page, top, columns, eligibility_x
    return None


def _anchor(pieces: list[tuple[float, float, str]], tokens: tuple[str, ...]) -> float:
    xs = [x for x, _, text in pieces if any(token in text.upper() for token in tokens)]
    return min(xs) if xs else 0.0


def _nearest(x: float, columns: dict[str, float]) -> str:
    best = ""
    distance = 48.0
    for key, anchor in columns.items():
        gap = abs(x - anchor)
        if gap < distance:
            best = key
            distance = gap
    return best
