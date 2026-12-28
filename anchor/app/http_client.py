"""NSE and BSE fetches. NSE's site only answers after a browser-like visit."""

from __future__ import annotations

import time

from curl_cffi import requests
from curl_cffi.const import CurlIpResolve, CurlOpt

from .config import DOWNLOAD_TIMEOUT, REQUEST_TIMEOUT

NSE_HOMES = ("https://www.nseindia.com/", "https://www.nseindia.in/")
BSE_API = "https://api.bseindia.com/BseIndiaAPI/api"
_PROFILES = ("chrome", "chrome146")


class HttpError(RuntimeError):
    pass


class HttpClient:
    def __init__(self) -> None:
        self._nse = None
        self._bse = None
        self._home = ""

    def nse_json(self, path: str):
        text = self._nse_text(path)
        if not text.lstrip()[:1] in "{[":
            raise HttpError(f"NSE did not return JSON for {path}")
        import json

        return json.loads(text)

    def bse_json(self, path: str):
        import json

        url = path if path.startswith("http") else f"{BSE_API}{path}"
        last = "no response"
        for attempt in range(3):
            try:
                response = self._bse_session().get(url, timeout=REQUEST_TIMEOUT)
            except Exception as exc:
                last = repr(exc)
                self._bse = None
                if attempt < 2:
                    time.sleep(1 + attempt)
                continue
            body = response.text or ""
            if response.status_code == 200 and body.lstrip()[:1] in "{[":
                return json.loads(body)
            last = f"HTTP {response.status_code}"
            self._bse = None
            if attempt < 2:
                time.sleep(1 + attempt)
        raise HttpError(f"BSE request failed ({last})")

    def published_at(self, url: str):
        """When the exchange file was published.

        NSE archive Last-Modified can move to the current time. The zip member
        time stays at the upload, and NSE writes that clock in India time.
        """
        from datetime import datetime, timedelta, timezone
        from email.utils import parsedate_to_datetime

        header = None
        try:
            response = self._plain().get(url, headers={"Range": "bytes=0-0"}, timeout=REQUEST_TIMEOUT)
            raw = response.headers.get("last-modified")
            if raw:
                parsed = parsedate_to_datetime(raw)
                if isinstance(parsed, datetime):
                    header = parsed
        except Exception:
            header = None
        packed = None
        if "nsearchives.nseindia.com" in (url or "") or (url or "").lower().endswith(".zip"):
            try:
                packed = _zip_published(self.download(url))
            except Exception:
                packed = None
        if packed and (header is None or header - packed > timedelta(hours=12)):
            return packed
        return header or packed

    def download(self, url: str) -> bytes:
        last = "no response"
        for attempt in range(3):
            try:
                response = self._plain().get(url, timeout=DOWNLOAD_TIMEOUT)
            except Exception as exc:
                last = repr(exc)
                time.sleep(1 + attempt)
                continue
            if response.status_code == 200 and not _is_html(response.content):
                return response.content
            last = f"HTTP {response.status_code}"
            time.sleep(1 + attempt)
        if "nseindia" in url:
            try:
                self._ensure_nse()
                response = self._nse.get(url, timeout=DOWNLOAD_TIMEOUT)
                if response.status_code == 200 and not _is_html(response.content):
                    return response.content
                last = f"HTTP {response.status_code}"
            except Exception as exc:
                last = repr(exc)
        raise HttpError(f"Download failed ({last})")

    def _nse_text(self, path: str) -> str:
        last = "HTTP 403"
        for attempt in range(4):
            try:
                self._ensure_nse()
                response = self._nse.get(self._home.rstrip("/") + path, timeout=REQUEST_TIMEOUT)
            except Exception as exc:
                last = repr(exc)
                self._nse = None
                time.sleep(1 + attempt)
                continue
            if response.status_code == 200 and not _is_html(response.content):
                return response.text
            last = f"HTTP {response.status_code}"
            self._nse = None
            time.sleep(1 + attempt)
        raise HttpError(f"NSE request failed ({last})")

    def _ensure_nse(self) -> None:
        if self._nse is not None:
            return
        for shift, home in enumerate(NSE_HOMES):
            profile = _PROFILES[shift % len(_PROFILES)]
            opened = _open_nse(profile, home)
            if opened is not None:
                self._nse, self._home = opened, home
                return
        raise HttpError("NSE request failed (HTTP 403)")

    def _plain(self):
        return _session("chrome", DOWNLOAD_TIMEOUT)

    def _bse_session(self):
        if self._bse is None:
            session = _session("chrome", REQUEST_TIMEOUT)
            session.headers.update(
                {
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "en-IN,en;q=0.9",
                    "Origin": "https://www.bseindia.com",
                    "Referer": "https://www.bseindia.com/",
                }
            )
            self._bse = session
        return self._bse


def _open_nse(profile: str, home: str):
    try:
        session = _session(profile, REQUEST_TIMEOUT)
    except Exception:
        return None
    session.headers.update({"Accept-Language": "en-IN,en;q=0.9"})
    page = home.rstrip("/") + "/market-data/all-upcoming-issues-ipo"
    try:
        home_response = session.get(home, timeout=REQUEST_TIMEOUT)
        if home_response.status_code != 200:
            return None
        page_response = session.get(page, timeout=REQUEST_TIMEOUT)
        if page_response.status_code != 200:
            return None
    except Exception:
        return None
    session.headers.update(
        {
            "Referer": page,
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        }
    )
    return session


def _session(profile: str, timeout: int):
    """Browser impersonation clears a normal timeout, so the limit is set again afterwards."""
    try:
        return requests.Session(
            impersonate=profile,
            timeout=timeout,
            curl_options={
                CurlOpt.IPRESOLVE: CurlIpResolve.V4,
                CurlOpt.CONNECTTIMEOUT_MS: min(15, timeout) * 1000,
                CurlOpt.TIMEOUT_MS: timeout * 1000,
            },
        )
    except Exception:
        return requests.Session(
            timeout=timeout,
            curl_options={
                CurlOpt.IPRESOLVE: CurlIpResolve.V4,
                CurlOpt.CONNECTTIMEOUT_MS: min(15, timeout) * 1000,
                CurlOpt.TIMEOUT_MS: timeout * 1000,
            },
        )


def _zip_published(blob: bytes):
    """Newest file time inside an NSE zip. Those clocks are India time."""
    import io
    import zipfile
    from datetime import datetime, timedelta, timezone

    if not blob or blob[:2] != b"PK":
        return None
    newest = None
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        for info in archive.infolist():
            if info.is_dir() or not info.date_time or info.date_time[0] < 1980:
                continue
            if newest is None or info.date_time > newest:
                newest = info.date_time
    if not newest:
        return None
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime(*newest, tzinfo=ist)


def _is_html(content: bytes) -> bool:
    sample = content[:800].lstrip().lower()
    return sample.startswith(b"<") or sample.startswith(b"<!doctype")
