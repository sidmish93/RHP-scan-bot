"""Current and forthcoming equity IPOs on NSE and BSE."""

from __future__ import annotations

import logging
import re
import time

from .http_client import HttpClient, HttpError

logger = logging.getLogger(__name__)
from .models import Issue, MoneyLeg
from .parse_anchor import split_bankers
from .parse_issue import (
    clean_value,
    company_key,
    parse_band,
    parse_date,
    parse_period,
    parse_anchor_shares,
    parse_structure,
)


def collect_issues(client: HttpClient) -> list[Issue]:
    nse = _load(_nse_issues, client, "NSE")
    bse = _load(_bse_issues, client, "BSE")
    if nse is None and bse is None:
        raise HttpError("NSE and BSE issue lists both failed")
    return _merge((nse or []) + (bse or []))


def _load(fetch, client: HttpClient, exchange: str) -> list[Issue] | None:
    try:
        return fetch(client)
    except Exception:
        logger.exception("%s issue list failed", exchange)
        return None


def nse_issue(client: HttpClient, symbol: str) -> Issue | None:
    symbol = symbol.upper().strip()
    listed = _listed_name(client, symbol)
    for series in ("EQ", "SME"):
        try:
            detail = client.nse_json(f"/api/ipo-detail?symbol={symbol}&series={series}")
        except HttpError:
            continue
        row = {"symbol": symbol, "series": series, "companyName": listed}
        issue = _from_nse_detail(detail, series, row)
        if issue and (issue.size_text or issue.anchor_url or issue.price_high is not None):
            return issue
    return None


def _nse_issues(client: HttpClient) -> list[Issue]:
    rows: list[dict] = []
    seen: set[str] = set()
    for path in ("/api/ipo-current-issue", "/api/all-upcoming-issues?category=ipo"):
        try:
            payload = client.nse_json(path)
        except HttpError:
            continue
        for row in payload if isinstance(payload, list) else []:
            symbol = str(row.get("symbol") or "").upper()
            if not symbol or symbol in seen:
                continue
            if _nse_series(row) is None:
                continue
            seen.add(symbol)
            rows.append(row)
    issues: list[Issue] = []
    for row in rows:
        series = _nse_series(row)
        symbol = str(row.get("symbol") or "").upper()
        try:
            detail = client.nse_json(f"/api/ipo-detail?symbol={symbol}&series={series}")
        except HttpError:
            time.sleep(0.4)
            continue
        issue = _from_nse_detail(detail, series or "EQ", row)
        if issue:
            issues.append(issue)
        time.sleep(0.35)
    return issues


def _bse_issues(client: HttpClient) -> list[Issue]:
    try:
        payload = client.bse_json("/GetPublicIssue_par_updated/w?flag=1")
    except HttpError as exc:
        logger.warning("BSE issue list was skipped: %s", exc)
        return []
    rows = [
        row
        for row in (payload.get("Table") or [])
        if str(row.get("IR_flag") or "").upper() == "IPO"
        and str(row.get("eXCHANGE_PLATFORM") or "").upper() in {"SME", "MAINBOARD"}
    ]
    issues: list[Issue] = []
    for row in rows:
        ipo_no = row.get("IPO_NO")
        try:
            detail = client.bse_json(f"/GetMkt_ISSUE_BBS_IPO/w?IPO_NO={ipo_no}")
        except HttpError:
            time.sleep(0.3)
            continue
        records = detail.get("IPONO_0") or []
        if records:
            issue = _from_bse(row, records[0])
            if issue:
                issues.append(issue)
        time.sleep(0.25)
    return issues


def _from_nse_detail(detail: dict, series: str, row: dict) -> Issue | None:
    info = {}
    for item in (detail.get("issueInfo") or {}).get("dataList") or []:
        title = clean_value(item.get("title"))
        if title:
            info[title] = clean_value(item.get("value"))
    symbol = (info.get("Symbol") or row.get("symbol") or "").upper()
    company = _choose_name(
        clean_value(row.get("companyName")),
        _name_on_page(detail),
        clean_value(detail.get("companyName")),
        symbol,
    )
    if not company and not info:
        return None
    fresh, ofs = parse_structure(info.get("Issue Size", ""))
    low, high = parse_band(info.get("Price Range", ""))
    opened, closed = parse_period(info.get("Issue Period", ""))
    if opened is None:
        opened = parse_date(row.get("issueStartDate") or row.get("ipoStartDate"))
        closed = parse_date(row.get("issueEndDate") or row.get("ipoEndDate"))
    face, _ = parse_band(info.get("Face Value", ""))
    anchor = _http_link(info.get("Anchor Allocation Report", ""))
    rhp = _http_link(info.get("Red Herring Prospectus", "")) or _http_link(info.get("Prospectus", ""))
    return Issue(
        company=company or symbol or "Unknown",
        company_key=company_key(company or symbol or ""),
        symbol=symbol or None,
        board="SME" if series == "SME" else "Mainboard",
        exchanges="NSE",
        open_date=opened,
        close_date=closed,
        listing_date=parse_date((detail.get("metaInfo") or {}).get("listingDate")),
        price_low=low,
        price_high=high,
        face_value=face,
        fresh=fresh,
        ofs=ofs,
        bankers=split_bankers(info.get("Book Running Lead Managers", "")),
        anchor_url=anchor,
        anchor_exchange="NSE" if anchor else None,
        anchor_urls={"NSE": anchor} if anchor else {},
        rhp_url=rhp,
        size_text=info.get("Issue Size", ""),
        anchor_shares=parse_anchor_shares(info.get("Issue Size", "")),
    )


def _from_bse(row: dict, record: dict) -> Issue | None:
    company = clean_value(record.get("ScripName") or row.get("Scrip_Name"))
    if not company:
        return None
    low, high = parse_band(clean_value(record.get("Price_Band") or row.get("Price_Band")))
    opened, closed = parse_period(clean_value(record.get("Issue_Period")))
    if opened is None:
        opened = parse_date(row.get("Start_Dt"))
        closed = parse_date(row.get("End_Dt"))
    anchor = _http_link(clean_value(record.get("Anchor_Details")))
    rhp = _http_link(clean_value(record.get("Prospectus_GID")))
    bankers = split_bankers(clean_value(record.get("Book_Running_Lead_Manager")))
    bankers += split_bankers(clean_value(record.get("Co_Book_Running_Lead_Manager")))
    platform = str(row.get("eXCHANGE_PLATFORM") or record.get("Exchange_Platform") or "")
    symbol = clean_value(record.get("Symbol")).upper() or None
    shares = _int(record.get("Issue_Size_No_of_shares")) or _int(row.get("IssueSize"))
    face, _ = parse_band(clean_value(record.get("Face_Value") or row.get("Face_Val")))
    return Issue(
        company=company,
        company_key=company_key(company),
        symbol=symbol,
        board="SME" if platform.upper() == "SME" else "Mainboard",
        exchanges="BSE",
        open_date=opened,
        close_date=closed,
        price_low=low,
        price_high=high,
        face_value=face,
        fresh=MoneyLeg(),
        ofs=MoneyLeg(),
        offer_shares=shares,
        bankers=bankers,
        anchor_url=anchor,
        anchor_exchange="BSE" if anchor else None,
        anchor_urls={"BSE": anchor} if anchor else {},
        rhp_url=rhp,
    )


def _merge(issues: list[Issue]) -> list[Issue]:
    merged: dict[str, Issue] = {}
    by_symbol: dict[str, str] = {}
    for issue in issues:
        key = issue.company_key
        if issue.symbol and issue.symbol in by_symbol:
            key = by_symbol[issue.symbol]
        current = merged.get(key)
        if current is None:
            merged[key] = issue
            if issue.symbol:
                by_symbol[issue.symbol] = key
            continue
        _fill(current, issue)
        if issue.symbol:
            by_symbol[issue.symbol] = key
    return list(merged.values())


def _fill(current: Issue, incoming: Issue) -> None:
    if incoming.exchanges not in current.exchanges:
        current.exchanges = "NSE and BSE"
    current.symbol = current.symbol or incoming.symbol
    current.open_date = current.open_date or incoming.open_date
    current.close_date = current.close_date or incoming.close_date
    current.listing_date = current.listing_date or incoming.listing_date
    current.price_low = current.price_low if current.price_low is not None else incoming.price_low
    current.price_high = current.price_high if current.price_high is not None else incoming.price_high
    current.face_value = current.face_value if current.face_value is not None else incoming.face_value
    if not current.fresh.stated and incoming.fresh.stated:
        current.fresh = incoming.fresh
    if not current.ofs.stated and incoming.ofs.stated:
        current.ofs = incoming.ofs
    current.offer_shares = current.offer_shares or incoming.offer_shares
    if incoming.bankers and (
        not current.bankers or incoming.exchanges == "NSE" or _messy(current.bankers)
    ):
        current.bankers = incoming.bankers
    current.anchor_urls.update(incoming.anchor_urls)
    if incoming.anchor_url and not current.anchor_url:
        current.anchor_url = incoming.anchor_url
        current.anchor_exchange = incoming.anchor_exchange
    current.rhp_url = current.rhp_url or incoming.rhp_url
    current.size_text = current.size_text or incoming.size_text
    current.anchor_shares = current.anchor_shares or incoming.anchor_shares


def _choose_name(list_name: str, page_name: str, detail_name: str, symbol: str) -> str:
    """NSE puts the trading symbol in companyName. The legal name is on the list or the page title."""
    for candidate in (list_name, page_name, detail_name):
        if candidate and candidate.upper() != symbol:
            return candidate
    return detail_name or symbol


def _name_on_page(detail: dict) -> str:
    for item in (detail.get("issueInfo") or {}).get("dataList") or []:
        title = clean_value(item.get("title"))
        if re.search(r"\b(limited|ltd|llp)\b", title, re.I):
            return title
    return ""


def _listed_name(client: HttpClient, symbol: str) -> str:
    for path in ("/api/ipo-current-issue", "/api/all-upcoming-issues?category=ipo"):
        try:
            payload = client.nse_json(path)
        except HttpError:
            continue
        for row in payload if isinstance(payload, list) else []:
            if str(row.get("symbol") or "").upper() != symbol:
                continue
            name = clean_value(row.get("companyName"))
            if name and name.upper() != symbol:
                return name
    return ""


def _nse_series(row: dict) -> str | None:
    blob = f"{row.get('series') or ''} {row.get('segment') or ''}".upper()
    symbol = str(row.get("symbol") or "").upper()
    if "DEBT" in blob or "NCD" in symbol or "DEBENTURE" in blob:
        return None
    if "SME" in blob:
        return "SME"
    return "EQ"


def _http_link(value: str) -> str | None:
    match = re.search(r"https?://\S+", value or "")
    if not match:
        return None
    return match.group(0).rstrip(">).,\"'")


def _int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(str(value).replace(",", "")))
    except ValueError:
        return None


def _messy(names: list[str]) -> bool:
    return any("^" in name or len(name) > 80 for name in names)
