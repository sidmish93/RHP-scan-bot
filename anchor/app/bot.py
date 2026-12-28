"""Telegram long-polling. The scan itself lives in scanner.py."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from .config import POLL_SECONDS, RHP_BOT_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, rhp_chats
from .documents import anchor_letter
from .format_alert import plain
from .http_client import HttpClient
from .scanner import Scanner
from .store import Store

logger = logging.getLogger(__name__)


def run_scan(store: Store, scanner: Scanner) -> None:
    """One pass for cron: read Telegram commands, check the exchanges, send, exit."""
    if not RHP_BOT_TOKEN:
        raise SystemExit(
            "Set RHP_BOT_TOKEN so the anchor PDF can be posted by the prospectus bot."
        )
    from telegram import Bot

    async def _once() -> None:
        bot = Bot(RHP_BOT_TOKEN)
        async with bot:
            found = await asyncio.to_thread(scanner.poll)
            await flush(bot, store, scanner)
            waiting = len(store.pending())
            logger.info("Scan finished. New items: %s. Still unsent: %s", found, waiting)
            if waiting and not rhp_chats():
                logger.warning("Alerts are waiting. The prospectus bot has no group chat to post to.")

    asyncio.run(_once())


def run_samples(scanner: Scanner) -> None:
    """Post the anchor books already out, so the group can see the PDF and the note."""
    if not RHP_BOT_TOKEN:
        raise SystemExit(
            "Set RHP_BOT_TOKEN so the sample can be posted by the prospectus bot."
        )
    chats = rhp_chats()
    if not chats:
        raise SystemExit("No group chat is configured.")
    from telegram import Bot

    async def _once() -> None:
        bot = Bot(RHP_BOT_TOKEN)
        async with bot:
            issues = await asyncio.to_thread(scanner.issues)
            anchored = [
                issue
                for issue in issues
                if issue.symbol and (issue.anchor_url or any(issue.anchor_urls.values()))
            ]
            if not anchored:
                raise SystemExit("No anchor book is published right now.")
            for issue in anchored:
                outgoing = await asyncio.to_thread(scanner.prepare_symbol, issue.symbol)
                messages = [
                    "Sample of an anchor book already published\n\n" + outgoing.messages[0]
                ]
                for chat_id in chats:
                    await _deliver_parts(
                        bot,
                        chat_id,
                        messages,
                        str(outgoing.pdf_path) if outgoing.pdf_path else None,
                        outgoing.filename,
                    )
                logger.info("Sent sample %s %s", issue.symbol, issue.company)

    asyncio.run(_once())


def run_bot(store: Store, scanner: Scanner) -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise SystemExit(
            "Set TELEGRAM_BOT_TOKEN in ipo-anchor-bot/.env. "
            "Create the bot with @BotFather, then open it in Telegram and send /start."
        )
    from telegram import InputFile
    from telegram.ext import Application, CommandHandler, ContextTypes

    async def post_init(app: Application) -> None:
        app.bot_data["scanner"] = scanner
        if TELEGRAM_CHAT_ID is not None:
            store.add_subscriber(TELEGRAM_CHAT_ID)
        app.create_task(_loop(app))

    async def _loop(app: Application) -> None:
        await asyncio.sleep(2)
        while True:
            try:
                await asyncio.to_thread(scanner.poll)
                await flush(app.bot, store, scanner)
            except Exception:
                logger.exception("Anchor scan failed")
            await asyncio.sleep(POLL_SECONDS)

    async def start(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat = update.effective_chat
        if not _allowed(chat.id):
            await update.message.reply_text("This bot sends alerts to a different chat.")
            return
        store.add_subscriber(chat.id)
        await update.message.reply_text(
            "Subscribed. New NSE and BSE anchor books will arrive here as a summary, then the PDF.\n"
            f"This chat id is {chat.id}.\n"
            "/open lists books already out. /latest sends the newest. /send SYMBOL sends one."
        )
        await flush(context.bot, store, scanner)

    async def stop(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        store.remove_subscriber(update.effective_chat.id)
        await update.message.reply_text("Stopped. Send /start to subscribe again.")

    async def scan(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(update.effective_chat.id):
            return
        await update.message.reply_text("Checking NSE and BSE.")
        found = await asyncio.to_thread(scanner.poll)
        await flush(context.bot, store, scanner)
        if not found:
            await update.message.reply_text("No new anchor book.")

    async def open_list(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(update.effective_chat.id):
            return
        issues = await asyncio.to_thread(scanner.issues)
        lines = []
        for issue in issues:
            if not issue.anchor_url:
                continue
            when = issue.open_date.isoformat() if issue.open_date else "date not set"
            lines.append(f"{issue.symbol or '—'}  {issue.company}  opens {when}")
        text = "Anchor books already published:\n" + "\n".join(lines) if lines else "No anchor book is out right now."
        await update.message.reply_text(text[:4000])

    async def latest(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(update.effective_chat.id):
            return
        await update.message.reply_text("Fetching the newest published anchor book.")
        try:
            outgoing = await asyncio.to_thread(scanner.latest)
        except LookupError as exc:
            await update.message.reply_text(str(exc))
            return
        await _deliver(context.bot, update.effective_chat.id, outgoing)
        store.remember_url(outgoing.anchor_url, outgoing.company, outgoing.symbol, outgoing.company_key)

    async def send_one(update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if not _allowed(update.effective_chat.id):
            return
        if not context.args:
            await update.message.reply_text("Usage: /send GUJVICTORY")
            return
        symbol = context.args[0]
        await update.message.reply_text(f"Fetching {symbol.upper()} from NSE.")
        try:
            outgoing = await asyncio.to_thread(scanner.prepare_symbol, symbol)
        except LookupError as exc:
            await update.message.reply_text(str(exc))
            return
        except Exception as exc:
            logger.exception("send %s failed", symbol)
            await update.message.reply_text(f"Could not build that alert: {exc}")
            return
        await _deliver(context.bot, update.effective_chat.id, outgoing)
        store.remember_url(outgoing.anchor_url, outgoing.company, outgoing.symbol, outgoing.company_key)

    async def _deliver(bot, chat_id: int, outgoing) -> None:
        await _deliver_parts(
            bot,
            chat_id,
            outgoing.messages,
            str(outgoing.pdf_path) if outgoing.pdf_path else None,
            outgoing.filename,
        )

    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stop", stop))
    app.add_handler(CommandHandler("scan", scan))
    app.add_handler(CommandHandler("open", open_list))
    app.add_handler(CommandHandler("latest", latest))
    app.add_handler(CommandHandler("send", send_one))
    app.run_polling(allowed_updates=["message"])


async def flush(bot, store: Store, scanner: Scanner | None = None) -> None:
    chats = rhp_chats()
    if not chats:
        return
    for pending_id, url, messages, pdf_path, filename, note_sent, pdf_sent in store.pending():
        path = _ready_pdf(pdf_path, url, filename, scanner)
        note_ok = bool(note_sent)
        pdf_ok = bool(pdf_sent) or not url
        for chat_id in chats:
            try:
                if not note_ok:
                    await _deliver_note(bot, chat_id, messages)
                    store.mark_note_sent(pending_id)
                    note_ok = True
                if not pdf_ok:
                    if not path:
                        raise FileNotFoundError("anchor PDF is missing")
                    await _deliver_pdf(bot, chat_id, path, filename)
                    store.mark_pdf_sent(pending_id)
                    pdf_ok = True
            except Exception:
                logger.exception("Could not deliver alert %s to chat %s", pending_id, chat_id)
        if note_ok and pdf_ok:
            store.mark_sent(pending_id)


def _ready_pdf(pdf_path: str | None, url: str | None, filename: str | None, scanner: Scanner | None) -> str | None:
    if pdf_path and Path(pdf_path).exists():
        return pdf_path
    if not url or scanner is None:
        return None
    try:
        blob = scanner.client.download(url)
        _name, pdf = anchor_letter(blob)
    except Exception:
        logger.exception("Could not download the anchor PDF again")
        return None
    from .config import PDF_DIR
    from .documents import save_pdf

    saved = save_pdf(PDF_DIR, filename or "anchor_allocation.pdf", pdf)
    return str(saved)


async def _deliver_note(bot, chat_id: int, messages: list[str]) -> None:
    for message in messages:
        await bot.send_message(chat_id=chat_id, text=plain(message)[:4096], disable_web_page_preview=True)


async def _deliver_pdf(bot, chat_id: int, pdf_path: str, filename: str | None) -> None:
    from telegram import InputFile

    with open(pdf_path, "rb") as handle:
        await bot.send_document(
            chat_id=chat_id,
            document=InputFile(handle, filename=filename or "anchor_allocation.pdf"),
        )


async def _deliver_parts(bot, chat_id: int, messages: list[str], pdf_path: str | None, filename: str | None) -> None:
    await _deliver_note(bot, chat_id, messages)
    if pdf_path and Path(pdf_path).exists():
        await _deliver_pdf(bot, chat_id, pdf_path, filename)


async def _send_text(bot, chat_id: int, html: str) -> None:
    await bot.send_message(chat_id=chat_id, text=plain(html)[:4096], disable_web_page_preview=True)


def _allowed(chat_id: int) -> bool:
    return TELEGRAM_CHAT_ID is None or chat_id == TELEGRAM_CHAT_ID


async def _consume_commands(bot, store: Store, scanner: Scanner) -> None:
    """Apply /start and the other commands that arrived since the last run."""
    kwargs = {"timeout": 0, "allowed_updates": ["message"]}
    offset = store.meta("telegram_offset")
    if offset:
        kwargs["offset"] = int(offset)
    updates = await bot.get_updates(**kwargs)
    if not updates:
        return
    for update in updates:
        message = update.message
        if message is None or not message.text:
            continue
        await _handle_command(bot, store, scanner, message)
    store.set_meta("telegram_offset", str(updates[-1].update_id + 1))


async def _handle_command(bot, store: Store, scanner: Scanner, message) -> None:
    command, args = _command_parts(message.text)
    chat_id = message.chat.id
    if command == "/start":
        if not _allowed(chat_id):
            await message.reply_text("This bot sends alerts to a different chat.")
            return
        store.add_subscriber(chat_id)
        await message.reply_text(
            "Subscribed. New NSE and BSE anchor books will arrive here as a summary, then the PDF.\n"
            f"This chat id is {chat_id}.\n"
            "/open lists books already out. /latest sends the newest. /send SYMBOL sends one."
        )
        return
    if command == "/stop":
        store.remove_subscriber(chat_id)
        await message.reply_text("Stopped. Send /start to subscribe again.")
        return
    if not _allowed(chat_id) or chat_id not in store.subscribers():
        await message.reply_text("Send /start first.")
        return
    if command == "/open":
        issues = await asyncio.to_thread(scanner.issues)
        lines = []
        for issue in issues:
            if not issue.anchor_url:
                continue
            when = issue.open_date.isoformat() if issue.open_date else "date not set"
            lines.append(f"{issue.symbol or '-'}  {issue.company}  opens {when}")
        text = "Anchor books already published:\n" + "\n".join(lines) if lines else "No anchor book is out right now."
        await message.reply_text(text[:4000])
        return
    if command == "/latest":
        await message.reply_text("Fetching the newest published anchor book.")
        try:
            outgoing = await asyncio.to_thread(scanner.latest)
        except LookupError as exc:
            await message.reply_text(str(exc))
            return
        await _deliver(bot, chat_id, outgoing)
        store.remember_url(outgoing.anchor_url, outgoing.company, outgoing.symbol, outgoing.company_key)
        return
    if command == "/send":
        if not args:
            await message.reply_text("Usage: /send GUJVICTORY")
            return
        await message.reply_text(f"Fetching {args[0].upper()} from NSE.")
        try:
            outgoing = await asyncio.to_thread(scanner.prepare_symbol, args[0])
        except LookupError as exc:
            await message.reply_text(str(exc))
            return
        except Exception as exc:
            logger.exception("send %s failed", args[0])
            await message.reply_text(f"Could not build that alert: {exc}")
            return
        await _deliver(bot, chat_id, outgoing)
        store.remember_url(outgoing.anchor_url, outgoing.company, outgoing.symbol, outgoing.company_key)
        return
    if command == "/scan":
        await message.reply_text("Checking NSE and BSE on this run.")


def _command_parts(text: str) -> tuple[str, list[str]]:
    parts = text.strip().split()
    if not parts or not parts[0].startswith("/"):
        return "", []
    return parts[0].split("@", 1)[0].lower(), parts[1:]


async def _deliver(bot, chat_id: int, outgoing) -> None:
    await _deliver_parts(
        bot,
        chat_id,
        outgoing.messages,
        str(outgoing.pdf_path) if outgoing.pdf_path else None,
        outgoing.filename,
    )
