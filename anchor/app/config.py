import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
PDF_DIR = DATA_DIR / "pdfs"
DB_PATH = DATA_DIR / "anchor_bot.sqlite"

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
_chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_CHAT_ID = int(_chat) if _chat else None

# The prospectus bot already posts DRHP and RHP notes to its group.
# Anchor PDFs go to that same group, from that same bot.
RHP_DIR = Path(os.environ.get("RHP_BOT_DIR", Path.home() / "RHP-scan-bot"))


def _rhp_value(name: str) -> str:
    value = os.environ.get(name, "").strip().strip('"')
    if value:
        return value
    path = RHP_DIR / ".env"
    if not path.exists():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


RHP_BOT_TOKEN = _rhp_value("RHP_BOT_TOKEN")
_rhp_chat = _rhp_value("RHP_CHAT_ID")
RHP_CHAT_ID = int(_rhp_chat) if _rhp_chat else None

try:
    POLL_SECONDS = max(60, int(os.environ.get("POLL_SECONDS", "300")))
except ValueError:
    POLL_SECONDS = 300

REQUEST_TIMEOUT = 40
DOWNLOAD_TIMEOUT = 120


def rhp_chats() -> list[int]:
    """Group chats the prospectus bot already posts to."""
    import json

    found: list[int] = []
    if RHP_CHAT_ID is not None and RHP_CHAT_ID < 0:
        found.append(RHP_CHAT_ID)
    state = RHP_DIR / "rhpbot" / "state" / "filings.json"
    if state.exists():
        try:
            payload = json.loads(state.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        for chat_id in payload.get("chats") or []:
            if isinstance(chat_id, int) and chat_id < 0 and chat_id not in found:
                found.append(chat_id)
    return found
