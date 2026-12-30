"""New DRHP, UDRHP, and RHP filings from SEBI's public-issue lists.

SEBI is the filing record. Draft offer documents (DRHP and UDRHP) and red herring
documents filed with the ROC (RHP) are separate lists, and a plain request returns
them. The exchange zip is only a copy, and it can leave out a document SEBI has
already posted.
"""

from __future__ import annotations

import datetime
import html
import http.cookiejar
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

DRAFTS = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=10"
RHPS = "https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=15&smid=11"

# SEBI often closes the row with </tr> and leaves the second cell unclosed.
_ROW = re.compile(r"<tr[^>]*>\s*<td>\s*([^<]+?)\s*</td>\s*<td>(.*?)</tr>", re.S | re.I)
_PDF = re.compile(r"https://www\.sebi\.gov\.in/[^\"'>]+?\.pdf", re.I)
_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
_LISTING = "https://www.sebi.gov.in/sebiweb/ajax/home/getnewslistinfo.jsp"


@dataclass(frozen=True)
class Filing:
    id: str
    kind: str
    company: str
    filed: str
    page: str
    abridged: str
    full: str


def filings() -> list[Filing]:
    found = []
    seen = set()
    for url, smid in ((DRAFTS, "10"), (RHPS, "11")):
        html_pages = [_get(url)]
        html_pages.extend(_later_pages(url, smid))
        for page_html in html_pages:
            for item in parse_listing(page_html, include_unlabelled=True):
                if item.id in seen:
                    continue
                seen.add(item.id)
                found.append(item)
    return found


def _later_pages(referer: str, smid: str, pages: int = 2) -> list[str]:
    """The next listing pages. A new filing can sit here if page 1 filled up between polls."""
    found = []
    next_value = "1"
    for _ in range(pages):
        payload = urllib.parse.urlencode(
            {
                "nextValue": next_value,
                "next": "n",
                "search": "",
                "fromDate": "",
                "toDate": "",
                "fromYear": "",
                "toYear": "",
                "deptId": "",
                "sid": "3",
                "ssid": "15",
                "smid": smid,
                "ssidhidden": "15",
                "intmid": "-1",
                "sText": "Filings",
                "ssText": "Public Issues",
                "smText": "",
                "doDirect": "-1",
            }
        ).encode()
        try:
            raw = _get(_LISTING, payload, referer)
        except Exception:
            break
        body = raw.split("#@#")[0]
        if not parse_listing(body) and "<tr" not in body.lower():
            break
        found.append(body)
        match = re.search(r"name=['\"]nextValue['\"][^>]*value=['\"]?(\d+)", raw, re.I)
        if not match:
            break
        next_value = match.group(1)
    return found


def parse_listing(html: str, *, include_unlabelled: bool = False) -> list[Filing]:
    items = []
    for date, cell in _ROW.findall(html or ""):
        title = _title(cell)
        kind = kind_of(title)
        # Some SEBI rows contain only the issuer. The feed category alone
        # cannot distinguish an RHP from a final prospectus: verify the PDF.
        if (not kind and include_unlabelled and re.search(r"\b(?:limited|ltd)\.?$", title, re.I)
                and not re.search(r"\b(?:notice|addendum|corrigendum|price band|prospectus)\b", title, re.I)):
            kind = "UNVERIFIED"
        if not kind:
            continue
        page = _page(cell)
        if not page:
            continue
        abridged, full = _pdfs(cell)
        items.append(
            Filing(
                id=page,
                kind=kind,
                company=_company(title),
                filed=_filed(date),
                page=page,
                abridged=abridged,
                full=full,
            )
        )
    return items


def kind_of(title: str) -> str | None:
    low = _SPACE.sub(" ", (title or "").replace("_", " ")).lower()
    if re.search(r"(?<![a-z])(?:addendum|corrigendum|corigendum|price band)\b", low):
        return None
    if "udrhp" in low or "updated draft red herring" in low:
        return "UDRHP"
    if "drhp" in low or "draft red herring" in low:
        return "DRHP"
    if re.search(r"(?<![a-z])rhp\b", low) or "red herring prospectus" in low:
        return "RHP"
    return None


def attach(filing: Filing, page_html: str) -> Filing:
    """The list often links only the abridged prospectus. The full file is on the page."""
    abridged, full = _pdfs(page_html)
    return Filing(
        filing.id,
        filing.kind,
        filing.company,
        filing.filed,
        filing.page,
        filing.abridged or abridged,
        filing.full or full,
    )


def _pdfs(html: str) -> tuple[str, str]:
    abridged = ""
    full = ""
    for url in _PDF.findall(html or ""):
        low = url.lower()
        if "commondocs" in low or low.endswith("_p.pdf"):
            abridged = abridged or url
        elif "attachdocs" in low or "file=" in (html or "").lower():
            full = full or url
    for url in re.findall(r"file=(https://www\.sebi\.gov\.in/[^\"'&\s]+\.pdf)", html or "", re.I):
        full = full or url
    for path in re.findall(r"file=(/sebi_data/[^\"'&\s]+\.pdf)", html or "", re.I):
        full = full or "https://www.sebi.gov.in" + path
    return abridged, full


def _page(cell: str) -> str:
    match = re.search(r"""href=["'](https://www\.sebi\.gov\.in/filings/[^"']+)["']""", cell, re.I)
    return match.group(1) if match else ""


def _company(title: str) -> str:
    title = re.sub(r"\b(limited)(?:\s+limited)+\b", r"\1", title, flags=re.I)
    title = re.sub(r"\s+IPO$", "", title, flags=re.I)
    half = len(title) // 2
    if half >= 8 and title[:half].strip().lower() == title[half:].strip().lower():
        title = title[:half].strip()
    title = re.sub(
        r"\b(limited|ltd\.?)[\s–—_-]+(?:U?DRHP|RHP)\d*\b.*$", r"\1", title, flags=re.I
    )
    parts = re.split(
        r"\s*[-–—_]\s*(?:U?DRHP|RHP|(?:Updated\s+)?(?:Draft\s+)?Red Herring Prospectus)\b",
        title,
        maxsplit=1,
        flags=re.I,
    )
    name = parts[0].strip(" -_") or title.strip()
    # A repeated title after the document type is not part of the name.
    name = re.split(r"\s+(?:Updated\s+)?(?:Draft\s+)?Red Herring Prospectus\b", name, maxsplit=1, flags=re.I)[0]
    return name.strip(" -_") or title.strip()


def _filed(raw: str) -> str:
    try:
        day = datetime.datetime.strptime(raw.strip(), "%b %d, %Y")
    except ValueError:
        return raw.strip()
    return day.strftime("%d %b %Y")


def _title(cell: str) -> str:
    match = re.search(r'title="(.*?)(?:"\s+class=|">)', cell or "", re.S)
    raw = match.group(1) if match else (cell or "")
    text = _text(raw)
    text = re.split(r"\s+(?:Draft\s+)?Abridged\b", text, maxsplit=1, flags=re.I)[0]
    return text.strip(" -\"'")


def _text(cell: str) -> str:
    return _SPACE.sub(" ", html.unescape(_TAGS.sub(" ", cell or ""))).strip()


def _get(url: str, data: bytes | None = None, referer: str = "") -> str:
    headers = {"User-Agent": "Mozilla/5.0"}
    if referer:
        headers["Referer"] = referer
    if data is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers["X-Requested-With"] = "XMLHttpRequest"
    request = urllib.request.Request(url, data=data, headers=headers)
    with _OPENER.open(request, timeout=40) as response:
        return response.read().decode("utf-8", "replace")
