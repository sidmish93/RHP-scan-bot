"""Find IPOs whose anchor book has just been published and build the chat alert."""

from __future__ import annotations

import logging
from dataclasses import replace

from .config import PDF_DIR
from .documents import anchor_letter, capital_structure_text, prospectus_pdf, save_pdf
from .exchanges import collect_issues, nse_issue
from .format_alert import bootstrap_message, format_messages
from .http_client import HttpClient, HttpError
from .models import Issue, Outgoing
from .parse_anchor import parse_anchor_pdf, stated_size
from .parse_capital import market_cap, parse_capital
from .store import Store

logger = logging.getLogger(__name__)


class Scanner:
    def __init__(self, store: Store, client: HttpClient | None = None) -> None:
        self.store = store
        self.client = client or HttpClient()
        self.last_issues: list[Issue] = []

    def poll(self) -> list[str]:
        issues = collect_issues(self.client)
        self.last_issues = issues
        return self._announce(issues)

    def _announce(self, issues: list[Issue]) -> list[str]:
        anchored = [issue for issue in issues if _sources(issue)]
        if not self.store.bootstrapped():
            for issue in anchored:
                self._record_sources(issue)
            self.store.set_bootstrapped()
            self.store.remember(
                Outgoing(
                    messages=[bootstrap_message(len(anchored))],
                    anchor_url="bootstrap",
                    company="bootstrap",
                    company_key="bootstrap",
                )
            )
            logger.info("Seeded %s anchor books already on the exchanges", len(anchored))
            return [f"seeded {len(anchored)}"]

        announced: list[str] = []
        for issue in anchored:
            sources = _sources(issue)
            if self.store.issue_announced(issue.company_key, issue.symbol):
                self._ignore_late_exchange(issue, sources)
                continue
            ordered = order_anchors(sources, self.client.published_at)
            for exchange, url in ordered:
                if self.store.failure_count(url) >= 5:
                    continue
                attempt = replace(issue, anchor_url=url, anchor_exchange=exchange, anchor_urls={exchange: url})
                try:
                    outgoing = self.prepare(attempt)
                except Exception as exc:
                    count = self.store.record_failure(url, str(exc))
                    logger.warning("Anchor alert for %s on %s failed (%s/5): %s", issue.symbol, exchange, count, exc)
                    continue
                self.store.remember(outgoing)
                self._record_sources(issue)
                announced.append(issue.company)
                logger.info("Queued %s anchor alert for %s", exchange, issue.company)
                break
            else:
                self._note_exhausted(issue, ordered)
        return announced

    def _ignore_late_exchange(self, issue: Issue, sources: list[tuple[str, str]]) -> None:
        for exchange, url in sources:
            if self.store.seen(url):
                continue
            logger.info("%s already alerted; ignoring the later %s file", issue.company, exchange)
            self.store.remember_url(url, issue.company, issue.symbol, issue.company_key)

    def _note_exhausted(self, issue: Issue, ordered: list[tuple[str, str]]) -> None:
        """Tell the chat once, but leave the IPO open so the other exchange can still trigger."""
        if not ordered or any(self.store.failure_count(url) < 5 for _, url in ordered):
            return
        notice = f"failed:{issue.company_key or issue.symbol}"
        if self.store.seen(notice):
            return
        _exchange, url = ordered[0]
        self.store.remember_url(notice, issue.company, issue.symbol, issue.company_key, announced=False)
        self.store.remember(
            Outgoing(
                messages=[
                    f"<b>{issue.company}</b>\n"
                    "An anchor file is on the exchange, but it could not be downloaded "
                    f"after several tries.\n{_escape(url)}"
                ],
                anchor_url=notice,
                company=issue.company,
                symbol=issue.symbol,
                company_key=issue.company_key,
            ),
            announced=False,
        )

    def _record_sources(self, issue: Issue, announced: bool = True) -> None:
        for _exchange, url in _sources(issue):
            self.store.remember_url(
                url,
                issue.company,
                issue.symbol,
                issue.company_key,
                announced=announced,
            )

    def issues(self) -> list[Issue]:
        self.last_issues = collect_issues(self.client)
        return self.last_issues

    def prepare_symbol(self, symbol: str) -> Outgoing:
        symbol = symbol.upper().strip()
        match = next((issue for issue in self.issues() if (issue.symbol or "").upper() == symbol), None)
        if match is None or not _sources(match):
            issue = nse_issue(self.client, symbol)
            if issue is None or not _sources(issue):
                raise LookupError(f"No anchor allocation is published on NSE or BSE for {symbol}.")
            match = issue
        return self.prepare(self._choose(match))

    def latest(self) -> Outgoing:
        issues = self.last_issues or self.issues()
        anchored = [issue for issue in issues if _sources(issue)]
        if not anchored:
            raise LookupError("No anchor book is published on NSE or BSE right now.")
        chosen = max(anchored, key=lambda issue: (issue.open_date is not None, issue.open_date))
        return self.prepare(self._choose(chosen))

    def _choose(self, issue: Issue) -> Issue:
        sources = _sources(issue)
        if not sources:
            return issue
        exchange, url = order_anchors(sources, self.client.published_at)[0]
        return replace(issue, anchor_url=url, anchor_exchange=exchange)

    def prepare(self, issue: Issue) -> Outgoing:
        if not issue.anchor_url:
            raise HttpError(f"{issue.company} has no anchor file")
        blob = self.client.download(issue.anchor_url)
        filename, pdf = anchor_letter(blob)
        book = parse_anchor_pdf(pdf)
        size = _anchor_size(pdf, book, issue)
        published = self.client.published_at(issue.anchor_url)
        mcap = self._market_cap(issue)
        stem = issue.symbol or issue.company_key.replace(" ", "_") or "anchor"
        path = save_pdf(PDF_DIR, f"{stem}_anchor_allocation.pdf", pdf)
        return Outgoing(
            messages=format_messages(issue, book, published, size, mcap),
            pdf_path=path,
            filename=f"{stem}_anchor_allocation.pdf" if not filename else f"{stem}_anchor_allocation.pdf",
            anchor_url=issue.anchor_url,
            company=issue.company,
            symbol=issue.symbol,
            company_key=issue.company_key,
        )

    def _market_cap(self, issue: Issue):
        """A missing prospectus must not hold back the anchor PDF."""
        url = issue.rhp_url
        if not url and issue.symbol:
            url = f"https://nsearchives.nseindia.com/content/ipo/RHP_{issue.symbol}.zip"
        if not url or issue.price_high is None:
            return None
        try:
            blob = self.client.download(url)
            capital = parse_capital(capital_structure_text(prospectus_pdf(blob)))
            found = market_cap(issue, capital)
        except Exception as exc:
            logger.warning("Post-issue market cap for %s was skipped: %s", issue.symbol or issue.company, exc)
            return None
        if found is None:
            logger.warning("Post-issue market cap for %s was not in the prospectus", issue.symbol or issue.company)
        return found


def _anchor_size(pdf: bytes, book, issue: Issue) -> tuple[int | None, int | None, float | None]:
    """The letter total, or the anchor portion already printed on the exchange page."""
    shares, amount, price = stated_size(pdf, book, issue.price_high)
    if shares:
        return shares, amount, price
    shares = issue.anchor_shares
    price = price or issue.price_high
    if shares and price:
        return shares, int(round(shares * price)), price
    return shares, amount, price


def order_anchors(sources: list[tuple[str, str]], published) -> list[tuple[str, str]]:
    """Earliest file first. A missing time keeps the source's existing place."""
    if len(sources) < 2:
        return list(sources)
    dated = []
    undated: list[tuple[str, str]] = []
    for source in sources:
        when = published(source[1])
        if when is None:
            undated.append(source)
        else:
            dated.append((when, source))
    if undated:
        return list(sources)
    dated.sort(key=lambda item: item[0])
    return [source for _, source in dated]


def _sources(issue: Issue) -> list[tuple[str, str]]:
    found = [(exchange, url) for exchange, url in issue.anchor_urls.items() if url]
    if not found and issue.anchor_url:
        found = [(issue.anchor_exchange or "NSE", issue.anchor_url)]
    return found


def _escape(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
