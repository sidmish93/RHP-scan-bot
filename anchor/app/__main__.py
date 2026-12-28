"""Run the bot, or print one anchor alert without Telegram.

    py -3 -m app
    py -3 -m app show GUJVICTORY
    py -3 -m app scan
    py -3 -m app samples
"""

from __future__ import annotations

import argparse
import logging
import sys

from .bot import run_bot, run_samples, run_scan
from .config import DB_PATH
from .format_alert import plain
from .http_client import HttpClient
from .scanner import Scanner
from .store import Store


def main(argv: list[str] | None = None) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description="NSE and BSE IPO anchor alerts on Telegram")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("bot", help="Watch the exchanges and message Telegram")
    show = sub.add_parser("show", help="Print one issue's summary and save its anchor PDF")
    show.add_argument("symbol")
    sub.add_parser("scan", help="Check once, send new alerts, and exit. Use this from cron.")
    sub.add_parser("samples", help="Post the anchor books already out, without treating them as new.")
    args = parser.parse_args(argv)

    store = Store(DB_PATH)
    scanner = Scanner(store, HttpClient())
    if args.command == "show":
        outgoing = scanner.prepare_symbol(args.symbol)
        print("\n\n".join(plain(message) for message in outgoing.messages))
        print(f"\nPDF: {outgoing.pdf_path}")
        return
    if args.command == "scan":
        run_scan(store, scanner)
        return
    if args.command == "samples":
        run_samples(scanner)
        return
    run_bot(store, scanner)


if __name__ == "__main__":
    main()
