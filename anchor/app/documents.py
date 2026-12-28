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
