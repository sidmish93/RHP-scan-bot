"""Who is subscribed, which anchor files were already announced, and what is still unsent."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Outgoing


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    k TEXT PRIMARY KEY,
                    v TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS subscribers (
                    chat_id INTEGER PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS seen (
                    url TEXT PRIMARY KEY,
                    company_key TEXT,
                    symbol TEXT,
                    company TEXT,
                    created TEXT NOT NULL,
                    announced INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS pending (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT,
                    messages TEXT NOT NULL,
                    pdf_path TEXT,
                    filename TEXT,
                    created TEXT NOT NULL,
                    sent INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS failures (
                    url TEXT PRIMARY KEY,
                    count INTEGER NOT NULL,
                    error TEXT
                );
                """
            )
            columns = {row[1] for row in db.execute("PRAGMA table_info(seen)")}
            if "announced" not in columns:
                db.execute("ALTER TABLE seen ADD COLUMN announced INTEGER NOT NULL DEFAULT 1")
            pending_columns = {row[1] for row in db.execute("PRAGMA table_info(pending)")}
            if "note_sent" not in pending_columns:
                db.execute("ALTER TABLE pending ADD COLUMN note_sent INTEGER NOT NULL DEFAULT 0")
            if "pdf_sent" not in pending_columns:
                db.execute("ALTER TABLE pending ADD COLUMN pdf_sent INTEGER NOT NULL DEFAULT 0")

    def bootstrapped(self) -> bool:
        return self._meta("bootstrapped") == "1"

    def set_bootstrapped(self) -> None:
        self._set_meta("bootstrapped", "1")

    def add_subscriber(self, chat_id: int) -> None:
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO subscribers (chat_id) VALUES (?)", (chat_id,))

    def remove_subscriber(self, chat_id: int) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM subscribers WHERE chat_id = ?", (chat_id,))

    def subscribers(self) -> list[int]:
        with self._connect() as db:
            return [row[0] for row in db.execute("SELECT chat_id FROM subscribers ORDER BY chat_id")]

    def seen(self, url: str) -> bool:
        with self._connect() as db:
            row = db.execute("SELECT 1 FROM seen WHERE url = ?", (url,)).fetchone()
        return row is not None

    def issue_announced(self, company_key: str, symbol: str | None) -> bool:
        """True once this IPO was sent or recorded, on either exchange."""
        with self._connect() as db:
            if symbol:
                row = db.execute(
                    "SELECT 1 FROM seen WHERE announced = 1 AND symbol = ?",
                    (symbol,),
                ).fetchone()
                if row:
                    return True
            if company_key:
                row = db.execute(
                    "SELECT 1 FROM seen WHERE announced = 1 AND company_key = ?",
                    (company_key,),
                ).fetchone()
                if row:
                    return True
        return False

    def remember(self, outgoing: Outgoing, announced: bool = True) -> None:
        now = _now()
        with self._connect() as db:
            _save_seen(
                db,
                outgoing.anchor_url,
                outgoing.company_key,
                outgoing.symbol,
                outgoing.company,
                now,
                announced=int(announced),
            )
            db.execute(
                """
                INSERT INTO pending (url, messages, pdf_path, filename, created, sent)
                VALUES (?, ?, ?, ?, ?, 0)
                """,
                (
                    outgoing.anchor_url,
                    json.dumps(outgoing.messages),
                    str(outgoing.pdf_path) if outgoing.pdf_path else None,
                    outgoing.filename,
                    now,
                ),
            )

    def remember_url(
        self,
        url: str,
        company: str,
        symbol: str | None,
        company_key: str,
        *,
        announced: bool = True,
    ) -> None:
        with self._connect() as db:
            _save_seen(db, url, company_key, symbol, company, _now(), announced=int(announced))

    def pending(self) -> list[tuple[int, str | None, list[str], str | None, str | None, int, int]]:
        with self._connect() as db:
            rows = db.execute(
                """
                SELECT id, url, messages, pdf_path, filename, note_sent, pdf_sent
                FROM pending WHERE sent = 0 ORDER BY id
                """
            ).fetchall()
        return [
            (row[0], row[1], json.loads(row[2]), row[3], row[4], int(row[5] or 0), int(row[6] or 0))
            for row in rows
        ]

    def mark_note_sent(self, pending_id: int) -> None:
        with self._connect() as db:
            db.execute("UPDATE pending SET note_sent = 1 WHERE id = ?", (pending_id,))

    def mark_pdf_sent(self, pending_id: int) -> None:
        with self._connect() as db:
            db.execute("UPDATE pending SET pdf_sent = 1 WHERE id = ?", (pending_id,))

    def mark_sent(self, pending_id: int) -> None:
        with self._connect() as db:
            db.execute("UPDATE pending SET sent = 1, note_sent = 1, pdf_sent = 1 WHERE id = ?", (pending_id,))

    def failure_count(self, url: str) -> int:
        with self._connect() as db:
            row = db.execute("SELECT count FROM failures WHERE url = ?", (url,)).fetchone()
        return int(row[0]) if row else 0

    def record_failure(self, url: str, error: str) -> int:
        count = self.failure_count(url) + 1
        with self._connect() as db:
            db.execute(
                """
                INSERT INTO failures (url, count, error) VALUES (?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET count = excluded.count, error = excluded.error
                """,
                (url, count, error[:500]),
            )
        return count

    def meta(self, key: str) -> str | None:
        return self._meta(key)

    def set_meta(self, key: str, value: str) -> None:
        self._set_meta(key, value)

    def _meta(self, key: str) -> str | None:
        with self._connect() as db:
            row = db.execute("SELECT v FROM meta WHERE k = ?", (key,)).fetchone()
        return row[0] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                (key, value),
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path)
        db.execute("PRAGMA journal_mode=WAL")
        return db


def _save_seen(db, url: str, company_key: str, symbol: str | None, company: str, now: str, announced: int) -> None:
    db.execute(
        """
        INSERT INTO seen (url, company_key, symbol, company, created, announced)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO UPDATE SET
            announced = MAX(seen.announced, excluded.announced),
            company_key = excluded.company_key,
            symbol = COALESCE(excluded.symbol, seen.symbol),
            company = excluded.company
        """,
        (url, company_key, symbol, company, now, announced),
    )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
