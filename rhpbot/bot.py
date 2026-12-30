"""Telegram bot for new SEBI DRHP, UDRHP, and RHP filings.

Run:  python -m rhpbot.bot --once
      python -m rhpbot.bot --samples
The token is read from RHP_BOT_TOKEN. --samples resends one DRHP, one RHP,
and one UDRHP already on SEBI's first page, without treating them as new.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import replace

from rhpbot.annexure import annexure_sellers, annexure_text
from rhpbot.columns import layout_issue, named_issue
from rhpbot.reconcile import issue_ok, same_issue, sellers_incomplete, settle
from rhpbot.register import confirm_bankers
from rhpbot.sebi import Filing, _company, _get, attach, filings, kind_of
from rhpbot.summary import has_business_section, needs_full_prospectus, prefer_fields, render, summarize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_PATH = os.path.join(ROOT, "rhpbot", "state", "filings.json")
MAX_BYTES = 48 * 1024 * 1024

WELCOME = (
    "RHP bot is on.\n"
    "I post a new DRHP, UDRHP, or RHP when it is filed with SEBI, with the "
    "issue size, fresh issue, offer for sale, bankers, and selling shareholders "
    "when the document states them."
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--samples", action="store_true")
    parser.add_argument("--kind", choices=("DRHP", "UDRHP", "RHP"))
    parser.add_argument("--company", action="append", default=[])
    args = parser.parse_args()
    if args.dry_run:
        for filing in filings():
            print(f"{filing.filed}  {filing.kind}  {filing.company}")
        return
    token = _load_token()
    state = _load_state()
    _ensure_chat(state)
    if args.samples:
        _send_samples(token, state, args.kind, args.company)
        return
    try:
        _learn_groups(
            token,
            state,
            "This group is connected. New DRHP, UDRHP, and RHP filings will be posted here.",
        )
    except Exception as exc:
        print("groups skipped: " + _redact(exc, token), flush=True)
    _poll(token, state)
    _save_state(state)


def _send_samples(token: str, state: dict, kind: str | None = None, companies: list[str] | None = None) -> None:
    """One already-filed example of each document, so the chat can be reviewed."""
    try:
        found = filings()
    except Exception as exc:
        print("feed error: " + _redact(exc, token), flush=True)
        return
    chosen = _pick_named(found, companies or []) or _pick_samples(found)
    if kind:
        chosen = [item for item in chosen if item.kind == kind]
    if not state["chats"]:
        print("RHP_CHAT_ID is missing", flush=True)
        return
    sent = 0
    for filing in chosen:
        try:
            text, files = _prepare(filing)
        except NotProspectus:
            continue
        text = "Sample of a filing already on SEBI\n\n" + text
        _broadcast(token, state, text, files)
        sent += 1
        print(f"sent {filing.kind} {filing.company} ({len(files)} files)", flush=True)
    print(f"{sent} samples, {len(state['chats'])} chats", flush=True)


def _pick_named(found: list[Filing], companies: list[str]) -> list[Filing]:
    chosen = []
    for hint in companies:
        key = hint.strip().lower()
        if not key:
            continue
        match = next((item for item in found if key in item.company.lower()), None)
        if match is None:
            print(f"not on the current page: {hint}", flush=True)
            continue
        if match not in chosen:
            chosen.append(match)
    return chosen


def _pick_samples(found: list[Filing]) -> list[Filing]:
    preferred = (("DRHP", "il jin"), ("RHP", "mahanadi"), ("UDRHP", "carlsberg"))
    chosen = []
    for kind, hint in preferred:
        match = next((item for item in found if item.kind == kind and hint in item.company.lower()), None)
        if match is None:
            match = next((item for item in found if item.kind == kind), None)
        if match is not None:
            chosen.append(match)
    return chosen


class NotProspectus(ValueError):
    """A definitive non-filing, not a temporary download or extraction failure."""


def _poll(token: str, state: dict) -> None:
    try:
        found = filings()
    except Exception as exc:
        print("feed error: " + _redact(exc, token), flush=True)
        return
    seen = set(state["seen"])
    fresh = [item for item in found if item.id not in seen]
    if not state["primed"]:
        state["primed"] = True
        state["seen"] = _trim([item.id for item in found])
        print(f"primed {len(found)} filings, 0 sent", flush=True)
        return
    sent = 0
    kept = list(state["seen"])
    for filing in fresh:
        # An older filing that only now appears on a later SEBI page was already public.
        # Record it, and do not post a backlog into the group.
        if _stale(filing.filed):
            kept.append(filing.id)
            continue
        try:
            text, files = _prepare(filing)
        except NotProspectus:
            kept.append(filing.id)
            continue
        except Exception as exc:
            print(f"prepare skipped: {exc}", flush=True)
            continue
        if not _broadcast(token, state, text, files):
            print(f"send skipped: {filing.company}", flush=True)
            continue
        kept.append(filing.id)
        state["recent"].append({"text": text, "id": filing.id})
        sent += 1
    state["seen"] = _trim(kept)
    state["recent"] = state["recent"][-30:]
    print(f"{sent} new filings, {len(state['chats'])} chats", flush=True)


def _verify_cover(filing: Filing, text: str, *, abridged: bool = False) -> Filing:
    """A listing labelled RHP or DRHP can link to only a correction notice."""
    prefix = " ".join(text[:14000].split())
    if re.search(r"\b(?:notice to investors\s*:\s*|view (?:this|the) )(?:addendum|corrigendum)\b", prefix, re.I):
        raise NotProspectus("amendment, not a new prospectus")
    if abridged or filing.kind != "UNVERIFIED":
        return filing
    heading = re.search(
        r"(?im)^[ \t]*((?:updated\s+)?(?:draft\s+)?red\s+herring\s+prospectus)\b",
        text[:1200],
    )
    if not heading:
        if not prefix:
            raise RuntimeError("unreadable prospectus cover")
        raise NotProspectus("no red herring prospectus heading")
    return replace(filing, kind=kind_of(heading[1]))


def _prepare(filing: Filing) -> tuple[str, list[tuple[str, bytes]]]:
    current = filing
    try:
        current = attach(filing, _get(filing.page))
    except Exception as exc:
        print(f"page skipped: {exc}", flush=True)
    fields: dict[str, str] = {}
    attachment: tuple[str, bytes] | None = None
    cover = ""
    source = b""
    full_data = b""
    full_failed = False
    if current.abridged:
        try:
            data = _download(current.abridged)
            cover = _pdf_text(data, full=False)
            _verify_cover(current, cover, abridged=True)
            fields = _read_fields(cover, data, current.company)
            attachment = ("abridged", data)
            source = data
        except NotProspectus:
            raise
        except Exception as exc:
            print(f"abridged skipped: {exc}", flush=True)
    need_full = current.kind == "UNVERIFIED" or not attachment or needs_full_prospectus(fields)
    if current.full and need_full:
        try:
            data = _download(current.full)
            full_text = _pdf_text(data, full=True)
            current = _verify_cover(current, full_text)
            fields = prefer_fields(fields, _read_fields(full_text, data, current.company))
            cover = cover or full_text
            full_data = data
            if not attachment:
                attachment = ("prospectus", data)
                source = data
        except NotProspectus:
            raise
        except Exception as exc:
            full_failed = True
            print(f"summary skipped: {exc}", flush=True)
    if not attachment or current.kind == "UNVERIFIED":
        raise RuntimeError("prospectus download failed")
    if full_failed and not any(fields.get(key) for key in ("fresh", "ofs", "total")):
        raise RuntimeError("prospectus has no readable issue sizes")
    if full_data and sellers_incomplete(fields):
        fields = _annexure_sellers(fields, full_data)
    elif source and sellers_incomplete(fields) and not full_data and current.full:
        try:
            full_data = _download(current.full)
            fields = _annexure_sellers(fields, full_data)
        except Exception as exc:
            print(f"annexure skipped: {exc}", flush=True)
    fields = _confirm(fields)
    current = replace(current, company=_cover_company(current.company, cover))
    text = render(current.kind, current.company, current.filed, fields, current.page, current.full)
    label, data = attachment
    return text, [(_filename(current, label), data)]


def _read_fields(text: str, data: bytes, company: str) -> dict[str, str]:
    """Keep the current parser, and use the column reader only when the parser does not add up."""
    fields = summarize(text)
    named = named_issue(text)
    layout = layout_issue(data)
    for label, second in (("named", named), ("layout", layout)):
        if second and not same_issue(fields, second):
            print(
                f"{label} reader differs: {company} parser="
                f"{fields.get('fresh')}|{fields.get('ofs')}|{fields.get('total')} "
                f"reader={second.get('fresh')}|{second.get('ofs')}|{second.get('total')}",
                flush=True,
            )
    # The layout reader is logged only. It still misreads split amounts.
    if not issue_ok(fields) and issue_ok(named):
        for key in ("fresh", "ofs", "total"):
            fields[key] = named[key]
        if fields.get("ofs") == "none":
            fields["sellers"] = "none"
    return fields


def _annexure_sellers(fields: dict[str, str], data: bytes) -> dict[str, str]:
    rows = annexure_sellers(annexure_text(data), fields.get("ofs", ""))
    if not rows:
        return fields
    chosen = dict(fields)
    joined = "; ".join(rows)
    if len(joined) > 2200:
        kept = []
        size = 0
        for row in rows:
            if size + len(row) > 1800:
                break
            kept.append(row)
            size += len(row) + 2
        kept.append(
            f"{len(rows)} selling shareholders add up to the offer for sale; complete list: see the prospectus"
        )
        joined = "; ".join(kept)
    chosen["sellers"] = joined
    return chosen


def _confirm(fields: dict[str, str]) -> dict[str, str]:
    chosen = dict(fields)
    if chosen.get("bankers"):
        chosen["bankers"] = confirm_bankers(chosen["bankers"])
    return settle(chosen)


def _trailing_company(text: str) -> str:
    """The issuer name is the last Limited phrase before the identity number."""
    cleaned = re.sub(r"\([^)]*\)\s*$", "", (text or "").strip())
    match = re.search(r"((?:[A-Z0-9][A-Za-z0-9.&'-]*\s+){0,8}Limited)\s*$", cleaned, re.I)
    if not match:
        return ""
    words = match[1].split()
    stop = {"offer", "prospectus", "built", "book", "act", "section", "please", "read"}
    kept = []
    for word in reversed(words):
        if word.lower().strip(".,") in stop:
            break
        kept.append(word)
    kept.reverse()
    if kept and len(kept[0]) == 1:
        kept = kept[1:]
    name = " ".join(kept)
    return name if name.lower().endswith("limited") and len(kept) >= 2 else ""


def _cover_case(name: str) -> str:
    if not name.isupper():
        return name
    words = []
    for word in name.title().split():
        words.append(word.upper() if len(word) <= 3 and word.isalpha() and word.lower() not in {"and", "the", "for", "of"} else word)
    return " ".join(words)


def _cover_company(listed: str, text: str) -> str:
    """Prefer a matching cover name when the listing has a typo or lost its suffix."""
    listed = _company(listed)
    cover = " ".join(text[:2000].split())
    # Allow a singular/plural discrepancy, but only immediately before the
    # issuer's corporate identity number, never in a promoter or banker name.
    base = re.sub(r"\s+(?:limited|ltd\.?|limite)$", "", listed, flags=re.I)
    words = [re.escape(w[:-1]) + "s?" if w.lower().endswith("s") and len(w) > 3 else re.escape(w)
             for w in base.split()]
    if words:
        name = re.search(r"\b" + " ".join(words) + r" Limited(?= Corporate Identity Number\b)", cover, re.I)
        if name and name[0].lower() != listed.lower():
            return base + " Limited" if name[0].lower() == (base + " Limited").lower() else name[0]
    legal = re.search(
        r"\b([A-Z][A-Z0-9 &'-]{2,60} \([A-Z0-9 &'-]{2,40}\) LIMITED)(?= CORPORATE IDENTITY NUMBER\b)",
        cover,
    )
    if legal and re.sub(r"[^a-z]", "", base.lower())[:4] in re.sub(r"[^a-z]", "", legal[1].lower()):
        return legal[1].title()
    cin = re.search(r"CORPORATE IDENTI(?:TY|FICATION) NUMBER", cover[:1800], re.I)
    legal_name = ""
    if cin:
        legal_name = _trailing_company(cover[:cin.start()])
    if not legal_name:
        found = re.search(re.escape(base) + r"\s+Limited\b", cover[:500], re.I)
        legal_name = found.group(0) if found else ""
    if legal_name and "private" not in legal_name.lower():
        cover_key = re.sub(r"[^a-z]", "", legal_name.lower())
        listed_key = re.sub(r"[^a-z]", "", listed.lower().replace("ltd", "limited"))
        close = cover_key == listed_key or listed_key.replace("limited", "") == cover_key.replace("limited", "")
        if close or (listed_key[:6] and listed_key[:6] in cover_key and len(cover_key) <= len(listed_key) + 4):
            return _cover_case(legal_name)
    if re.search(r"(?:limited|ltd\.?|llp)\.?$", listed or "", re.I):
        return listed
    match = re.search(re.escape(listed) + r"[A-Za-z]*", text or "", re.I)
    if match and len(match.group(0)) > len(listed):
        return match.group(0)
    return listed


def _stale(filed: str) -> bool:
    try:
        day = datetime.datetime.strptime(filed, "%d %b %Y")
    except ValueError:
        return False
    return (datetime.datetime.now() - day).days > 10


def _pdf_text(data: bytes, full: bool) -> str:
    """Cover, plus the primary-business section when the prospectus is the full document.

    An abridged prospectus is that summary. A full prospectus prints the same
    section after the definitions and the risk factors, so those pages are not
    part of the summary.
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = reader.pages
    if not full:
        return "\n".join((page.extract_text() or "") for page in pages[:30])
    cover = [(page.extract_text() or "") for page in pages[:12]]
    if has_business_section("\n".join(cover)):
        return "\n".join(cover)
    previous = cover[-1] if cover else ""
    for index in range(12, len(pages)):
        text = pages[index].extract_text() or ""
        if has_business_section(previous[-500:] + "\n" + text):
            following = pages[index + 1].extract_text() or "" if index + 1 < len(pages) else ""
            return "\n".join(cover + [text, following])
        if _is_our_business_page(text):
            extra = [(page.extract_text() or "") for page in pages[index + 1:index + 5]]
            return "\n".join(cover + [text, *extra])
        previous = text
    return "\n".join(cover)


def _is_our_business_page(text: str) -> bool:
    """The chapter page, not the contents line that only points at it."""
    if re.search(r"OUR BUSINESS\s*\.{4,}", text or "", re.I):
        return False
    return re.search(r"(?m)^[ \t]*OUR BUSINESS\b", text or "") is not None


def _download(url: str) -> bytes:
    last = "no response"
    for attempt in range(3):
        try:
            return _download_once(url)
        except Exception as exc:
            last = str(exc)
            if attempt == 2:
                break
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(last)


def _quote_url(url: str) -> str:
    """SEBI file names sometimes contain spaces."""
    parts = urllib.parse.urlsplit(url)
    path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def _download_once(url: str) -> bytes:
    request = urllib.request.Request(_quote_url(url), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        length = response.headers.get("Content-Length")
        if length and length.isdigit() and int(length) > MAX_BYTES:
            raise ValueError("file is too large to attach")
        chunks = []
        total = 0
        while True:
            block = response.read(65536)
            if not block:
                break
            total += len(block)
            if total > MAX_BYTES:
                raise ValueError("file is too large to attach")
            chunks.append(block)
    data = b"".join(chunks)
    if length and length.isdigit() and len(data) != int(length):
        raise ValueError("download was incomplete")
    if b"%PDF" not in data[:1024]:
        raise ValueError("download was not a PDF")
    return data


def _filename(filing: Filing, label: str) -> str:
    raw = f"{filing.company} {filing.kind} {label}.pdf"
    cleaned = re.sub(r'[<>:"/\\|?*\n\r]+', " ", raw)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:100]


def _broadcast(token: str, state: dict, text: str, files: list[tuple[str, bytes]]) -> bool:
    _groups_only(state)
    delivered = False
    for chat_id in list(state["chats"]):
        if chat_id not in state["chats"]:
            continue
        target = chat_id
        try:
            _send(token, target, text)
        except RuntimeError as exc:
            moved = _migrated_chat_id(exc)
            if moved is None:
                print(f"send to {chat_id} failed: {_redact(exc, token)}", flush=True)
                continue
            already = moved in state["chats"]
            _replace_chat(state, chat_id, moved)
            print(f"group {chat_id} moved to {moved}", flush=True)
            if already:
                continue
            target = moved
            try:
                _send(token, target, text)
            except RuntimeError as exc2:
                print(f"send to {moved} failed: {_redact(exc2, token)}", flush=True)
                continue
        delivered = True
        for name, data in files:
            try:
                _send_file(token, target, name, data)
            except RuntimeError as exc:
                print(f"send to {target} failed: {_redact(exc, token)}", flush=True)
    return delivered


def _send(token: str, chat_id: int, text: str) -> None:
    _api(token, "sendMessage", {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True})
    time.sleep(0.4)


def _send_file(token: str, chat_id: int, filename: str, data: bytes) -> None:
    boundary = "----RhpBotBoundary7f3a9c"
    kind = "application/pdf" if filename.lower().endswith(".pdf") else "application/octet-stream"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="chat_id"\r\n\r\n'
        f"{chat_id}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="document"; filename="{filename}"\r\n'
        f"Content-Type: {kind}\r\n\r\n"
    ).encode()
    body = head + data + f"\r\n--{boundary}--\r\n".encode()
    _api(
        token,
        "sendDocument",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        timeout=90,
    )
    time.sleep(0.4)


def _api(token: str, method: str, payload: dict | None = None, timeout: int = 30, data: bytes | None = None, headers: dict | None = None):
    url = f"https://api.telegram.org/bot{token}/{method}"
    if data is None:
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"} if data else {}
    last = "no response"
    for attempt in range(5):
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = json.loads(response.read().decode())
            if not body.get("ok"):
                raise RuntimeError(f"{method} refused")
            return body.get("result")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")
            last = f"{method} {exc.code} {_redact(detail, token)}"
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 4:
                break
        except Exception as exc:
            last = f"{method} {_redact(exc, token)}"
            if attempt == 4:
                break
        time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(last)


def _load_token() -> str:
    path = os.path.join(ROOT, ".env")
    token = os.environ.get("RHP_BOT_TOKEN", "")
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            if line.startswith("RHP_BOT_TOKEN="):
                token = line.split("=", 1)[1].strip().strip('"')
    if not token:
        sys.exit("RHP_BOT_TOKEN is missing")
    return token


def _group_event(update: dict) -> tuple[str, int] | None:
    """A group join or leave. Private chats are left to the saved chat id."""
    member = update.get("my_chat_member")
    if member:
        chat = member.get("chat") or {}
        if chat.get("type") not in ("group", "supergroup"):
            return None
        chat_id = chat.get("id")
        status = (member.get("new_chat_member") or {}).get("status")
        if not isinstance(chat_id, int):
            return None
        if status in ("member", "administrator", "creator"):
            return ("join", chat_id)
        if status in ("left", "kicked"):
            return ("leave", chat_id)
        return None
    chat = (update.get("message") or {}).get("chat") or {}
    chat_id = chat.get("id")
    if chat.get("type") in ("group", "supergroup") and isinstance(chat_id, int):
        return ("join", chat_id)
    return None


def _apply_group_event(state: dict, event: tuple[str, int]) -> str:
    kind, chat_id = event
    welcomed = state.setdefault("welcomed", [])
    if kind == "join":
        added = chat_id not in state["chats"]
        if added:
            state["chats"].append(chat_id)
        if chat_id not in welcomed:
            welcomed.append(chat_id)
        return "added" if added else "kept"
    removed = chat_id in state["chats"]
    state["chats"] = [item for item in state["chats"] if item != chat_id]
    state["welcomed"] = [item for item in welcomed if item != chat_id]
    return "removed" if removed else "kept"


def _migrated_chat_id(exc: BaseException) -> int | None:
    text = str(exc)
    key = '"migrate_to_chat_id":'
    start = text.find(key)
    if start < 0:
        return None
    raw = []
    for char in text[start + len(key):].lstrip():
        if char == "-" or char.isdigit():
            raw.append(char)
        else:
            break
    if not raw or raw == ["-"]:
        return None
    return int("".join(raw))


def _replace_chat(state: dict, old_id: int, new_id: int) -> None:
    def swap(items: list) -> list:
        result = []
        for item in items:
            item = new_id if item == old_id else item
            if item not in result:
                result.append(item)
        return result

    state["chats"] = swap(state.get("chats", []))
    state["welcomed"] = swap(state.get("welcomed", []))


def _note_group(token: str, state: dict, chat_id: int, note: str) -> None:
    print(f"group {chat_id}", flush=True)
    try:
        _send(token, chat_id, note)
    except RuntimeError as exc:
        moved = _migrated_chat_id(exc)
        if moved is None:
            print(f"send to {chat_id} failed: {_redact(exc, token)}", flush=True)
            return
        already = moved in state["chats"]
        _replace_chat(state, chat_id, moved)
        print(f"group {chat_id} moved to {moved}", flush=True)
        if already:
            return
        try:
            _send(token, moved, note)
        except RuntimeError as exc2:
            print(f"send to {moved} failed: {_redact(exc2, token)}", flush=True)


def _settle_groups(token: str, state: dict) -> None:
    """Drop a basic group id after Telegram upgrades that group to a supergroup."""
    for chat_id in list(state["chats"]):
        if chat_id >= 0 or str(chat_id).startswith("-100"):
            continue
        try:
            _api(token, "sendChatAction", {"chat_id": chat_id, "action": "typing"})
        except RuntimeError as exc:
            moved = _migrated_chat_id(exc)
            if moved is None:
                print(f"group {chat_id} skipped: {_redact(exc, token)}", flush=True)
                continue
            _replace_chat(state, chat_id, moved)
            print(f"group {chat_id} moved to {moved}", flush=True)


def _learn_groups(token: str, state: dict, note: str) -> None:
    """Remember a group the bot was added to, without resending filings already seen."""
    _settle_groups(token, state)
    for _ in range(10):
        updates = _api(
            token,
            "getUpdates",
            {
                "timeout": 0,
                "offset": state.get("offset", 0),
                "allowed_updates": ["message", "my_chat_member"],
            },
            timeout=20,
        )
        if not updates:
            return
        for update in updates:
            state["offset"] = int(update["update_id"]) + 1
            event = _group_event(update)
            if event is None:
                continue
            result = _apply_group_event(state, event)
            if result == "added":
                _note_group(token, state, event[1], note)
            elif result == "removed":
                print(f"left {event[1]}", flush=True)


def _groups_only(state: dict) -> None:
    """Personal chats stay off the list. Delivery is the group only."""
    state["chats"] = [chat_id for chat_id in state.get("chats", []) if isinstance(chat_id, int) and chat_id < 0]
    state["welcomed"] = [chat_id for chat_id in state.get("welcomed", []) if isinstance(chat_id, int) and chat_id < 0]


def _ensure_chat(state: dict) -> None:
    _groups_only(state)
    raw = os.environ.get("RHP_CHAT_ID", "").strip()
    if not raw:
        return
    chat_id = int(raw)
    if chat_id >= 0:
        return
    if chat_id not in state["chats"]:
        state["chats"].append(chat_id)
    if chat_id not in state["welcomed"]:
        state["welcomed"].append(chat_id)


def _load_state() -> dict:
    if not os.path.exists(STATE_PATH):
        return {"seen": [], "chats": [], "welcomed": [], "recent": [], "primed": False, "offset": 0}
    with open(STATE_PATH, encoding="utf-8") as handle:
        state = json.load(handle)
    for key, value in (("seen", []), ("chats", []), ("welcomed", []), ("recent", []), ("primed", False), ("offset", 0)):
        state.setdefault(key, value)
    return state


def _save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle, sort_keys=True, separators=(",", ":"))
    os.replace(tmp, STATE_PATH)


def _trim(ids: list[str]) -> list[str]:
    kept = []
    seen = set()
    for item_id in ids:
        if item_id not in seen:
            seen.add(item_id)
            kept.append(item_id)
    return kept[-5000:]


def _redact(value, token: str) -> str:
    return str(value).replace(token, "<token>")


if __name__ == "__main__":
    main()
