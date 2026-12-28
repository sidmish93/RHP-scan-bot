"""Turn an exchange zip or PDF into the anchor letter and a prospectus excerpt."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from pypdf import PdfReader

from .parse_anchor import parse_anchor_pdf


def anchor_letter(blob: bytes) -> tuple[str, bytes]:
    pdfs = _pdfs(blob)
    if not pdfs:
        raise ValueError("The exchange file is not a PDF or a zip of PDFs")
    if len(pdfs) == 1:
        return pdfs[0]
    return max(pdfs, key=lambda item: len(parse_anchor_pdf(item[1]).investors))


def prospectus_pdf(blob: bytes) -> bytes:
    """The red herring prospectus inside an exchange zip or PDF. The GID is skipped."""
    chosen: tuple[str, bytes] | None = None
    for name, data in _pdfs(blob):
        if "gid" in name.lower():
            continue
        head = _pages(data, 1).lower()
        if "general information document" in head[:600]:
            continue
        if chosen is None or len(data) > len(chosen[1]):
            chosen = (name, data)
    if chosen is None:
        raise ValueError("The exchange file has no prospectus PDF")
    return chosen[1]


def capital_structure_text(data: bytes) -> str:
    """The capital-structure table, which states shares before and after the issue."""
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    for index, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        flat = re.sub(r"\s+", " ", text).lower()
        if "capital structure" not in flat or "paid" not in flat:
            continue
        if "before the issue" not in flat and "before the offer" not in flat and "prior to the issue" not in flat and "prior to the offer" not in flat:
            continue
        following = ""
        if index + 1 < len(reader.pages):
            following = reader.pages[index + 1].extract_text() or ""
        return text + "\n" + following
    return ""


def prospectus_excerpt(blob: bytes, pages: int = 4) -> str:
    best = ""
    for name, data in _pdfs(blob):
        if "gid" in name.lower():
            continue
        text = _pages(data, pages)
        head = text[:600].lower()
        if "general information document" in head:
            continue
        if "selling shareholder" in text.lower() or "offer for sale" in text.lower():
            return text
        if len(text) > len(best):
            best = text
    return best


def pdf_prose(data: bytes, pages: int = 2) -> str:
    return _pages(data, pages)


def save_pdf(directory: Path, filename: str, data: bytes) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("_") or "anchor.pdf"
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    path = directory / safe
    path.write_bytes(data)
    return path


def _pdfs(blob: bytes) -> list[tuple[str, bytes]]:
    if blob[:5] == b"%PDF-":
        return [("anchor.pdf", blob)]
    if blob[:2] != b"PK":
        return []
    found: list[tuple[str, bytes]] = []
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for info in archive.infolist():
            if info.is_dir() or not info.filename.lower().endswith(".pdf"):
                continue
            found.append((Path(info.filename).name, archive.read(info)))
    return found


def _pages(data: bytes, count: int) -> str:
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    parts = []
    for index, page in enumerate(reader.pages):
        if index >= count:
            break
        parts.append(page.extract_text() or "")
    return "\n".join(parts)
