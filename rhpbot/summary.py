"""Short ECM summary from the cover of a DRHP, UDRHP, or RHP."""

from __future__ import annotations

import re
from decimal import Decimal

_SPACE = re.compile(r"\s+")
_BANK = re.compile(
    r"((?:[0-9]{2,4}\s+ONE\s+)?[A-Z][A-Za-z0-9&.,'’\-()][A-Za-z0-9&.,'’\-() ]{2,80}?(?i:Limited|LLP)|BNP Paribas)"
)
# A size cell is either "Not applicable" or "up to N equity shares ... aggregating up to ₹X".
# The rupee amount may still be the unset placeholder [●].
_PLACEHOLDER = r"\[(?:●|•|)\]"
_SIZE = re.compile(
    r"(?:(?:fresh issue(?:\s+and\s+offer\s+for\s+sale)?|offer\s+for\s+sale)\s+of\s+)?"
    rf"(?:up\s+to\s+)?(?P<shares>{_PLACEHOLDER}|[\d,]+)\s+equity\s+shares"
    r"(?:\s*\([^)]{0,40}\))?"
    r"(?:,?\s+(?:each\s+)?(?:(?:of|bearing|having)\s+face\s+value\s+(?:of\s+)?|of\s+)"
    r"₹\s*(?P<face>\d+(?:\.\d+)?)(?:\s*/-)?(?:\s+each)?)?"
    r"(?:\s*\([^)]{0,40}\))?"
    rf"(?:(?!(?:up\s+to\s+)?(?:{_PLACEHOLDER}|[\d,]+)\s+equity\s+shares).){{0,180}}?"
    rf"aggregating(?:\s+up)?\s+to\s+₹?\s*(?P<amount>{_PLACEHOLDER}|[\d,]+(?:\.\d+)?)\s*\*?\s*"
    r"(?P<unit>lakhs?|crores?|millions?)?"
    r"|(?P<na>\bnot\s+applicable\b|\bn\.a\.(?=\s|$)|\bnil\b)"
    rf"|(?<!price of )(?<!premium of )(?:up\s+to\s+)?₹\s*(?P<bare>{_PLACEHOLDER}|[\d,]+(?:\.\d+)?)\s*(?P<bare_unit>lakhs?|crores?|millions?)",
    re.I,
)


def summarize(text: str) -> dict[str, str]:
    """Pull the fields that fit in a phone message. Missing fields are omitted."""
    text = _rupee(text or "")
    collapsed = _SPACE.sub(" ", text).strip()
    fields: dict[str, str] = {}
    # The issue table is found by its own heading, wherever the cover banner sits.
    fields.update(_issue(collapsed))
    narrative = _narrative_issue(collapsed)
    if narrative and (not _complete_issue(fields) or not _issue_balanced(fields)):
        fields.update(narrative)

    banks = _bankers(collapsed)
    if banks:
        fields["bankers"] = ", ".join(banks)

    if fields.get("ofs") == "none":
        fields["sellers"] = "none"
    elif sellers := _sellers(collapsed):
        if _partial_sellers(sellers, fields.get("ofs", ""), collapsed):
            sellers.append("Other selling shareholders: see the prospectus")
        fields["sellers"] = "; ".join(sellers)

    business = _business(text or "")
    if business:
        fields["business"] = business
    return fields


def render(kind: str, company: str, filed: str, fields: dict[str, str], page: str, full: str) -> str:
    lines = [f"{kind} · {company}"]
    if filed:
        lines.append(f"SEBI · {filed}")
    lines.append("")
    for label, key in (
        ("Fresh issue", "fresh"),
        ("Offer for sale", "ofs"),
        ("Total issue", "total"),
    ):
        if key in fields:
            lines.append(f"{label}: {fields[key]}")
    if any(key in fields for key in ("bankers", "sellers")):
        lines.append("")
    if "bankers" in fields:
        lines.append(f"Bankers: {fields['bankers']}")
    if "bankers" in fields and "sellers" in fields:
        lines.append("")
    if "sellers" in fields:
        lines.extend(_seller_lines(fields["sellers"]))
    if "business" in fields:
        lines.append("")
        lines.append("Business: " + fields["business"])
    lines.append("")
    if full:
        lines.append(full)
    elif page:
        lines.append(page)
    return "\n".join(lines).strip()


def _seller_lines(sellers: str) -> list[str]:
    """One selling shareholder per line, so a long offer-for-sale list stays readable."""
    if sellers.strip().lower() == "none":
        return ["Selling shareholders: none"]
    if sellers.strip().lower() in {"could not be confirmed, see pdf", "not stated in prospectus"}:
        return [f"Selling shareholders: {sellers}"]
    names = [part.strip() for part in sellers.split(";") if part.strip()]
    if not names:
        return ["Selling shareholders: none"]
    return ["Selling shareholders:"] + [f"• {name}" for name in names]


def _issue(cover: str) -> dict[str, str]:
    """Fresh, offer for sale, then total, in the order of the cover table.

    "Not applicable" belongs to whichever column it sits in. A cell whose price
    is still [●] keeps the share count instead of being dropped.
    """
    # Ligatures expand when uppercased; normalise before using character offsets.
    cover = _rupee(cover).replace("ﬀ", "ff")
    upper = cover.upper()
    begin = _issue_start(cover)
    if begin < 0:
        return {}
    finish = upper.find("RISKS IN RELATION", begin)
    if finish < 0:
        finish = begin + 1600
    block = _repair_issue(cover[begin:finish])
    # The eligibility column is sometimes misspelled. Do not jump past the
    # actual sizes to a later "Eligibility for the Offer" chapter reference.
    boundary = re.search(r"\beligibi?li?ty\b", block[:300], re.I)
    header = block[:boundary.start()] if boundary else ""
    data = block[boundary.end():] if boundary else block
    stop = re.search(
        r"\b(?:The|This) (?:Issue|Offer) is (?:being )?made\b"
        r"|\bDetails of (?:the )?(?:offer for sale|(?:promoter )?selling shareholders?)\b",
        data, re.I,
    )
    if stop:
        data = data[:stop.start()]
    matches = list(_SIZE.finditer(data))[:3]
    unit = _unit_hint(data)
    cells = [_size_text(m, unit) for m in matches]
    if re.search(r"\btype(?: of offer)? offer for sale(?: size)? total offer size\b", header, re.I):
        cells.insert(0, "none")
    elif re.search(r"\btype fresh issue(?: size)? total (?:issue|offer) size\b", header, re.I) and not re.search(
        r"\boffer for sale\b", header, re.I
    ):
        # A fresh-only cover has no sale column. A later "not applicable" or a
        # stray placeholder is not an offer for sale.
        fresh = next((cell for cell in cells if cell != "none" and not cell.startswith("up to ₹[●]")), "")
        total = next((cell for cell in reversed(cells) if "equity shares" in cell), fresh)
        cells = [fresh, "none", total or fresh]
    elif len(matches) == 3 and (matches[2]["bare"] or "").startswith("["):
        count = _confirmed_total(cover, matches)
        if count:
            cells[2] = _size_text(matches[0], unit, count)
    fields = dict(zip(_ISSUE_KEYS, cells))
    # A single-leg issue's total may be just an unpriced rupee placeholder.
    total = fields.get("total", "")
    if not total or total.startswith(("up to [●]", "up to ₹[●]")):
        fresh, ofs = fields.get("fresh"), fields.get("ofs")
        if fresh and ofs and (fresh == "none") != (ofs == "none"):
            leg = fresh if ofs == "none" else ofs
            if not total or not leg.startswith("up to [●]"):
                fields["total"] = leg
    ofs = fields.get("ofs", "")
    if not ofs or ofs.startswith("up to [●]"):
        sale = re.search(r"up to ([\d,]+)\s+equity shares(?!\s+of face value)", data, re.I)
        if sale and sale[1] not in (fields.get("fresh") or "") and sale[1] not in (fields.get("total") or ""):
            fields["ofs"] = f"up to {sale[1]} equity shares"
    return _attach_face(fields, block)


def _attach_face(fields: dict[str, str], block: str) -> dict[str, str]:
    """A priced rupee amount still has a face value when the cover states one."""
    faces = re.findall(r"face value ₹([\d.]+)", " ".join(fields.values()))
    if not faces:
        faces = re.findall(r"face value(?: of)?\s*₹\s*(\d+(?:\.\d+)?)", block or "", re.I)
    unique = list(dict.fromkeys(faces))
    if len(unique) != 1:
        return fields
    face = unique[0]
    for key in _ISSUE_KEYS:
        value = fields.get(key, "")
        if value.startswith("₹") and "face value" not in value:
            fields[key] = f"{value}, face value ₹{face}"
    return fields


def _confirmed_total(cover: str, matches: list[re.Match]) -> str | None:
    """Fill an unpriced total only if the offer narrative confirms both legs."""
    fresh, ofs, total = matches
    if not all(re.match(r"\d", m["shares"] or "") and m["amount"].startswith("[") for m in (fresh, ofs)):
        return None
    units = {(v or "").lower().rstrip("s") for v in (fresh["unit"], ofs["unit"], total["bare_unit"])}
    if fresh["face"] != ofs["face"] or len(units) != 1:
        return None
    narrative = re.search(
        r"initial public offer(?:ing)? of (?:up to )?(\d[\d,]*)\*? equity shares", cover[:16000], re.I
    )
    count = sum(int(m["shares"].replace(",", "")) for m in (fresh, ofs))
    return narrative[1] if narrative and count == int(narrative[1].replace(",", "")) else None


def _issue_start(cover: str) -> int:
    """The offer table, not a sentence that only points at another chapter."""
    upper = cover.upper()
    # Prefer the first actual cover table over a later, higher-priority phrase
    # such as "details of the Offer size: Offer ... of which ..." in the summary.
    table = re.search(
        r"\bDETAILS OF (?:THE )?(?:PUBLIC )?(?:ISSUE|OFFER)(?: TO (?:THE )?PUBLIC)?"
        r"(?: AND SELLING SHAREHOLDERS)? TYPER? "
        r"(?:OF (?:OFFER|ISSUE) )?(?:FRESH (?:ISSUE|OFFER)|OFFER FOR SALE)\b", upper[:6000],
    )
    if table:
        return table.start()
    typed = re.search(r"\bTYPE FRESH ISSUE OFFER FOR SALE OFFER SIZE\b", upper[:2500])
    if typed:
        return typed.start()
    for marker in (
        "DETAILS OF THE OFFER TO THE PUBLIC",
        "DETAILS OF OFFER TO THE PUBLIC",
        "DETAILS OF THE ISSUE TO THE PUBLIC",
        "DETAILS OF THE ISSUE TO PUBLIC",
        "DETAILS OF THE ISSUE OF THE EQUITY",
        "DETAILS OF THE PUBLIC ISSUE",
        "DETAILS OF THE ISSUE",
        "DETAILS OF ISSUE",
        "DETAILS OF THE OFFER TO PUBLIC",
        "DETAILS OF THE OFFER",
        "DETAILS OF OFFER",
        "FRESH ISSUE SIZE",
        "FRESH ISSUE",
    ):
        start = 0
        while True:
            at = upper.find(marker, start)
            if at < 0:
                break
            window = cover[at : at + 180]
            if re.search(r"\bsee\b|beginning on page|\bof which\b", window, re.I):
                start = at + len(marker)
                continue
            # The selling-shareholder heading is not the issue-size table.
            if re.match(r"DETAILS OF (?:THE )?OFFER FOR SALE", window, re.I):
                start = at + len(marker)
                continue
            return at
    return -1


def _repair_issue(block: str) -> str:
    """Join a number or a word that the PDF split across a line."""
    block = re.sub(r"\[\s*[●•]\s*\]", "[●]", block)
    block = re.sub(r"(?<=\d)\s+(?=\d)", "", block)
    block = re.sub(r"aggregat\s*i\s*n\s*g", "aggregating", block, flags=re.I)
    block = re.sub(r"\baggregating up (?=₹)", "aggregating up to ", block, flags=re.I)
    block = re.sub(r"\baggregating u (?=₹)", "aggregating up to ", block, flags=re.I)
    block = re.sub(
        r"((?:up to\s+)?[\d,]+\s+equity shares(?:\s+of face value(?:\s+of)?\s+₹\s*[\d.]+\s*(?:/-)?(?:\s+each)?)?"
        r"(?:\s*\([^)]{0,40}\))?)"
        r"\s+(?=up to\s+₹)",
        r"\1 aggregating up to ₹[●] million ",
        block,
        flags=re.I,
    )
    block = re.sub(r"\bequity share(?= of face value)", "equity shares", block, flags=re.I)
    block = re.sub(r"applicab\s*l\s*e", "applicable", block, flags=re.I)
    # Footnotes belong to the count, not a separate issue-size cell.
    block = re.sub(r"(?<=[\d\]])\s*(?:[*#^@$±]+|\(\d{1,2}\))\s*(?=equity shares\b)", " ", block, flags=re.I)
    block = re.sub(r"\bupto\b", "up to", block, flags=re.I)
    block = re.sub(
        r"\((?:the\s+)?[“\"]?(?:Offer|Issue) Price[”\"]?\)\s*aggregating up to ₹\s*(?:\[●\]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)",
        " ",
        block,
        flags=re.I,
    )
    block = re.sub(r"\(rupees?\s+(?:\[●\]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)\)", " ", block, flags=re.I)
    block = re.sub(r"(\[(?:●|•)\])\s*\*", r"\1", block)
    # Some abridged covers print the rupee sign after the figure: 10₹, [●]₹.
    block = re.sub(r"(\[(?:●|•)\])\s*₹", r"₹\1", block)
    block = re.sub(r"([\d,]+(?:\.\d+)?)\s*₹", r"₹\1", block)
    return block


def _unit_hint(block: str) -> str:
    found = re.findall(r"\b(lakhs?|crores?|millions?)\b", block or "", re.I)
    return found[-1] if found else "million"


def _rupee(text: str) -> str:
    """Older prospectuses print the rupee mark as a backtick."""
    return (text or "").replace("`", "₹").replace("\uf0b7", "●").replace("\uf0b7", "●")


def _issue_balanced(fields: dict[str, str]) -> bool:
    from rhpbot.reconcile import issue_balance

    if issue_balance(fields) is False:
        return False
    fresh = re.search(r"₹\s*([\d,.]+)\s*crore", fields.get("fresh") or "")
    total = re.search(r"₹\s*([\d,.]+)\s*crore", fields.get("total") or "")
    if fresh and total and float(total[1].replace(",", "")) < float(fresh[1].replace(",", "")):
        return False
    ofs = re.search(r"₹\s*([\d,.]+)\s*crore", fields.get("ofs") or "")
    if fresh and ofs and not total:
        return False
    return True


def _narrative_issue(text: str) -> dict[str, str]:
    """Read the offer from the cover paragraph when the table is missing or inconsistent."""
    window = text[:60000]
    fresh_amt = re.search(
        rf"fresh issu(?:e|ance) of (?:up to )?{_PLACEHOLDER} equity shares[^.]{{0,80}}?aggregating up to ₹\s*([\d,.]+)\s*(million|crores?|lakhs?)"
        rf"|fresh issu(?:e|ance) of (?:up to )?[\d,]+ equity shares[^.]{{0,80}}?aggregating up to ₹\s*([\d,.]+)\s*(million|crores?|lakhs?)",
        window, re.I,
    )
    ofs_shares = re.search(r"offer for sale of up to ([\d,]+)\s+equity shares", window, re.I)
    ofs_amt = re.search(
        rf"offer for sale of up to (?:{_PLACEHOLDER}|[\d,]+)\s+equity shares(?:(?!offer for sale).){{0,220}}?aggregating up to ₹\s*({_PLACEHOLDER}|[\d,.]+)\s*(million|crores?|lakhs?)",
        window, re.I,
    )
    total_amt = re.search(
        r"aggregating up to ₹\s*([\d,.]+)\s*(million|crores?|lakhs?).{0,40}?comprising a fresh issu(?:e|ance)",
        window, re.I,
    )
    face = re.search(r"face value (?:of )?₹\s*(\d+(?:\.\d+)?)\s*each", window, re.I)
    if not fresh_amt and not ofs_shares and not ofs_amt:
        return {}
    fields = {}
    if fresh_amt:
        amount = fresh_amt[1] or fresh_amt[3]
        unit = fresh_amt[2] or fresh_amt[4]
        fields["fresh"] = _crore(amount, unit)
    elif re.search(r"\bfresh issue\b.{0,40}\bnot applicable\b|\bno fresh issue\b", window, re.I):
        fields["fresh"] = "none"
    if ofs_amt and re.match(r"[\d,]", ofs_amt[1] or ""):
        fields["ofs"] = _crore(ofs_amt[1], ofs_amt[2])
    elif ofs_shares:
        fields["ofs"] = f"up to {ofs_shares[1]} equity shares"
    elif re.search(rf"offer for sale of up to {_PLACEHOLDER} equity shares", window, re.I):
        fields["ofs"] = "up to [●] equity shares, aggregating up to ₹[●] million"
    if total_amt:
        fields["total"] = _crore(total_amt[1], total_amt[2])
    elif fields.get("fresh") and fields.get("ofs") == "none":
        fields["total"] = fields["fresh"]
    if face:
        for key, value in list(fields.items()):
            if value and value != "none" and "face value" not in value:
                fields[key] = f"{value}, face value ₹{face[1]}"
    if fields.get("fresh") and fields.get("ofs") and not fields.get("total"):
        fields["total"] = "up to [●] equity shares, aggregating up to ₹[●] million"
    return fields if fields.get("fresh") and fields.get("ofs") else {}


def _size_text(match: re.Match, unit_hint: str = "million", share_count: str | None = None) -> str:
    if match.group("na"):
        return "none"
    amount = match.group("amount") or match.group("bare")
    unit = match.group("unit") or match.group("bare_unit") or unit_hint
    if amount and not str(amount).startswith("["):
        text = _crore(amount, unit)
        face = match.group("face")
        return f"{text}, face value ₹{face}" if face else text
    shares = share_count or match.group("shares") or "[●]"
    share_text = "up to [●] equity shares" if str(shares).startswith("[") else f"up to {shares} equity shares"
    parts = [share_text]
    face = match.group("face")
    if face:
        parts.append(f"of face value ₹{face} each")
    unit_word = "million"
    if unit.lower().startswith("lakh"):
        unit_word = "lakhs"
    elif unit.lower().startswith("crore"):
        unit_word = "crore"
    if match.group("bare"):
        return f"up to ₹[●] {unit_word}"
    parts.append(f"aggregating up to ₹[●] {unit_word}")
    if len(parts) == 3:
        return f"{parts[0]} {parts[1]}, {parts[2]}"
    return f"{parts[0]}, {parts[1]}"


def _bank_name(raw: str) -> str:
    name = re.sub(r"^.*(?:TELEPHONE|LOGO|PERSON|CONTACT DETAILS)\s+", "", raw, flags=re.I)
    name = re.sub(r"^.*(?:QR CODE[^)]*\)|[UL]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}|INM\d+)\s+", "", name, flags=re.I)
    name = re.sub(r"^\(?BRLMs?\)\s*", "", name, flags=re.I)
    name = re.sub(r"^.*\b(?:DRHP|RHP|UDRHP)\)\s*", "", name, flags=re.I)
    name = re.sub(r"^(?:to be\s+)", "", name, flags=re.I)
    name = re.sub(r"^.*\bextension\s+\d+\)\s*", "", name, flags=re.I)
    name = re.sub(r"^.*\bbook running lead managers?\s+", "", name, flags=re.I)
    name = re.sub(r"^(?:contact)\s+", "", name, flags=re.I)
    name = re.sub(r"^(?:.*\b)?(?:and\s+)?e-\s*mail\s+", "", name, flags=re.I)
    name = re.sub(r"^(?:formerly\s+known\s+as\s+)+", "", name, flags=re.I)
    name = re.sub(r"^(?:(?i:id|details)|[a-z])\s+", "", name)
    # A footnote from the previous sentence is not the firm. An initial such as J.P. stays.
    parts = re.split(r"(?<![A-Z])\.\s+", name)
    if len(parts) > 1 and re.search(r"(?i)(?:limited|llp)$", parts[-1].strip()):
        name = parts[-1]
    name = _SPACE.sub(" ", name).strip(" .,-")
    if name.isupper():
        name = name.title()
    name = _bank_acronyms(name)
    low = name.lower()
    if not name or low in {"private limited", "limited", "llp"} or any(
        skip in low for skip in ("telephone", "logo", "bse limited", "national stock", "stock exchange")
    ):
        return ""
    return name


def _bank_acronyms(name: str) -> str:
    """Title case turns ICICI into Icici. Keep the market acronyms."""
    for word in ("ICICI", "IIFL", "HDFC", "SBI", "IDBI", "JM", "DAM", "HSBC", "CLSA", "PNB", "BOI", "UBS", "SMC"):
        name = re.sub(rf"\b{word}\b", word, name, flags=re.I)
    return re.sub(r"\bBofa\b", "BofA", name)


# The abridged prospectus schedule item, not a sentence that happens to say "we are".
_SECTION = re.compile(
    r"(?:summary\s+of\s+(?:the\s+)?primary\s+business"
    r"(?:\s+of\s+(?:our|the)\s+(?:company|bank))?(?:\s+and\s+[^.\n]{3,80}?\b(?:limited|subsidiar(?:y|ies))\b)?"
    r"|(?<![A-Za-z])primary\s+business(?=\s+[a-h][.)]))"
    r"(?:\s*[.:](?=\s))?",
    re.I,
)
# The section after it. The name in quotes is only a pointer to that chapter.
_INDUSTRY = re.compile(r"(?<![“\"‘'])\b(?:\w{1,2}[.)]\s*)?summary\s+of\s+(?:(?:the|our)\s+)?industry\b", re.I)
# A full stop inside 4.4 times or a web address does not end the sentence.
_IN_SENTENCE = r"(?:[^.]|\.(?=\w))"
# The next outline item. The period that closes the previous sentence stays in that sentence.
_OUTLINE = re.compile(
    r"(?<![:;,])(?<!\band)(?<!\bor)\s+\(?[a-h]\)(?=\s+[A-Z])"
    r"|\s+[a-h][.)](?=\s+[A-Z])"
    r"|\s+(?:[1-9]|1[0-2])[.)](?=\s+[A-Z])"
    r"|(?:^|(?<! [a-h]\.\s)(?<=\.\s))business overview\b"
    r"|➢",
    re.I,
)
# The first line under the chapter's overview: "We ...", "Our brand ...", or "Quadrant is ...".
_OPENING = re.compile(
    r"^[ \t]*(?:(?:We|Our)\b(?! (?:fiscal|financial)\b)(?! Company,)"
    r"|(?!(?:The|This|These|In|As|India|Indian|Global|Note|Source)\b)[A-Z][\w&]*(?: [A-Z][\w&]*){0,5} "
    r"(?:is|was|operates|provides|offers|manufactures|has)\b)",
    re.M,
)
# A schedule label such as "Manufacturing and Selling:" is the next item.
# Case-sensitive so an ordinary sentence is not cut at a lowercase word.
_COLON_HEADING = re.compile(
    r"(?<=\.)\s+[A-Z][A-Za-z&]+"
    r"(?:\s+(?:and|of|the|for|in|to|by|our|or|&|[A-Z][A-Za-z&]+)){0,6}"
    r":\s+(?=[A-Z])"
)
# The schedule label in front of the first sentence, for example
# "Business overview – products or services offered by our Company".
_LABEL = re.compile(
    r"^(?:our business model|who we are|"
    r"(?:(?:the )?business overview\b\s*[,–\-:]?\s*)?"
    r"(?:including (?:the )?)?(?:products?\s*(?:and|or|/)\s*services(?: offer(?:ed)?)?"
    r"|(?:products?|services) offer(?:ed)?)(?: by (?:our|the) company)?"
    r"|(?:the )?business overview\s*[,–\-:]\s*(?:products?|services)(?=\s+(?:we|our|the)\b)"
    r"|(?:the )?business overview)\s*[:\-–]?\s*",
    re.I,
)
_SENTENCE_END = re.compile(
    r"(?<!\bi\.e)(?<!\be\.g)(?<!\bno)(?<!\bmr)(?<!\bms)(?<!\bmrs)(?<!\bdr)(?<!\brs)(?<! s)[.!?](?=\s|$)", re.I
)
_ISSUE_KEYS = ("fresh", "ofs", "total")


def has_business_section(text: str) -> bool:
    return _section_end(text or "") >= 0


def _complete_issue(fields: dict[str, str]) -> bool:
    return (
        all(fields.get(key) for key in _ISSUE_KEYS)
        and fields["total"] != "none"
        and not (fields["fresh"] == fields["ofs"] == "none")
    )


def needs_full_prospectus(fields: dict[str, str]) -> bool:
    """An abridged file can be a checklist with no offer. The prospectus still has to be read."""
    from rhpbot.reconcile import issue_balance, sellers_incomplete

    if not _complete_issue(fields):
        return True
    if issue_balance(fields) is False:
        return True
    if sellers_incomplete(fields):
        return True
    if not fields.get("bankers"):
        return True
    return _poor_business(fields.get("business", ""))


def prefer_fields(primary: dict[str, str], fallback: dict[str, str]) -> dict[str, str]:
    """Keep a real description and fill whatever the first document left out."""
    from rhpbot.reconcile import issue_ok

    chosen = dict(primary)
    # A missed cell shifts the others. Never splice two partial tables together.
    if (not issue_ok(primary) and issue_ok(fallback)) or (not _complete_issue(primary) and _complete_issue(fallback)):
        if fallback.get("sellers") or primary.get("sellers") == "none":
            chosen.pop("sellers", None)
        for key in _ISSUE_KEYS:
            chosen[key] = fallback[key]
        if fallback.get("sellers"):
            chosen["sellers"] = fallback["sellers"]
    elif not any(primary.get(key) for key in _ISSUE_KEYS):
        chosen.update({key: fallback[key] for key in _ISSUE_KEYS if fallback.get(key)})
    for key, value in fallback.items():
        if key in _ISSUE_KEYS:
            continue
        if key == "sellers" and value == "none" and chosen.get("ofs") != "none":
            continue
        if key == "business" and _poor_business(chosen.get("business", "")) and not _poor_business(value):
            chosen["business"] = value
        elif key not in chosen:
            chosen[key] = value
    if chosen.get("ofs") == "none":
        chosen["sellers"] = "none"
    return chosen


def _poor_business(text: str) -> bool:
    """A checklist or a pointer to another chapter, not a description of the company."""
    raw = (text or "").strip()
    low = raw.lower()
    if len(low) < 25:
        return True
    if raw[:1] in "•➢*-–—.(" or low.startswith("beginning on page"):
        return True
    if "beginning on page" in low or "➢" in raw or "for further details" in low:
        return True
    if "for further and complete information" in low or low.startswith("unless otherwise"):
        return True
    # The chapter's disclaimer, or the list of chapters and page numbers that closes it.
    if "read in conjunction with" in low or re.search(r"\bpages? \d+(?:, ?\d+){3}", low):
        return True
    if re.match(r"^\d{4}\b", raw) or raw[:1].islower():
        return True
    return False


def _business(text: str) -> str:
    """The prose under the primary-business heading, through the next heading.

    The paragraph may open with the company's name. When that heading is only a
    label, the description is the first lettered subsection. A later heading,
    including one that sits on its own line, is the next item. A checklist that
    only points at a later chapter is not the description.
    """
    end = _section_end(text)
    if end >= 0:
        region = text[end:end + 6000]
        industry = _INDUSTRY.search(region)
        if industry:
            region = region[:industry.start()]
        # A lone digit on a line between a decimal and its unit is part of
        # the measurement, not a page number (e.g. "3.8\n0\nGW").
        region = re.sub(r"(\d+\.\d+)[ \t]*\n[ \t]*(\d)(?=[ \t]*\n\s*(?:GW|MW|kW)\b)", r"\1\2", region)
        region = re.sub(
            r"(\w)-\s*\n(?:\s*\n)*\d{1,2} According to[\s\S]{0,500}?\n\s*\d{2,3}\s*\n\s*",
            r"\1",
            region,
        )
        region = re.sub(r"(\w)-\s*\n\s*", r"\1-", region)
        prose = _business_body(_SPACE.sub(" ", _cut_at_heading_line(region)))
        # A new section can be the only punctuation after the closing sentence.
        # Never complete a fragment cut off by the PDF window or a table.
        if (industry and _SPACE.sub(" ", region).strip().endswith(prose)
                and re.search(r"\. [A-Z][^.]{0,100}\bwe (?:also )?(?:offer|provide|operate|manufacture)\b[^.]+[a-z]$", prose)):
            prose += "."
        body = _clean_business(prose)
        if not _poor_business(body):
            return body
        # A two-column page can print the heading after the opening sentence.
        before = _clean_business(_before_heading(text[:end]))
        if not _poor_business(before):
            return before
        # The opening sentence is already in this section. A later chapter is not it.
        engaged = _engaged_paragraph(_SPACE.sub(" ", text[end:]), from_start=True)
        return engaged or _chapter_blurb(text)
    engaged = _engaged_paragraph(_SPACE.sub(" ", text))
    return engaged or _chapter_blurb(text) or _chapter_opening(text)


def _before_heading(text: str) -> str:
    """The description that a broken reading order placed above the heading."""
    flat = _SPACE.sub(" ", text or "").strip()
    window = flat[-1800:]
    preferred = list(
        re.finditer(r"((?:We|Our Company|The Company)\b[^.]{20,400}\.)", window)
    )
    if preferred:
        return preferred[-1].group(1).strip()
    sentences = re.findall(r"([A-Z][^.]{24,400}\.)", window)
    if not sentences:
        return ""
    chosen = sentences[-1].strip()
    if chosen.lower().startswith(("summary of", "details of", "risk")):
        return ""
    return chosen


def _clean_business(body: str) -> str:
    body = re.sub(
        r"^(?:about (?:our|the) company|overview of the business|our business|overview)\s*[:\-–—]?\s*",
        "",
        body,
        flags=re.I,
    )
    body = re.sub(
        r"\s*For (?:further|more) (?:details|information|and complete information), (?:please\s+)?(?:see|refer to)\b.*$",
        "",
        body,
        flags=re.I,
    )
    body = re.sub(r"\[Remainder of this page has intentionally been left blank\.\]", "", body, flags=re.I)
    body = re.split(
        r"\s+(?:The (?:table below|following table)\b|The break-?up of\b(?=[^.]{0,300}\bas follows\b)"
        r"|For details of total income split|"
        r"Set out below are details of the revenue|"
        r"Details of (?:a breakdown of our )?revenue\b(?=.{0,350}provided below))",
        body, maxsplit=1, flags=re.I,
    )[0]
    # A pointer can also sit inside the description. Only that sentence goes.
    body = re.sub(
        r"\s*\b(?:For (?:(?:further|more|additional) )?(?:details|information|a comparison)|Further, also see)\b"
        rf"(?:[^.]{{0,160}}?\b(?:see|refer)\b)?{_IN_SENTENCE}*(?:\.|$)",
        "",
        body,
        flags=re.I,
    )
    body = re.sub(r"\s+following ministries:.*$", "", body, flags=re.I)
    body = re.sub(r"([A-Za-z][A-Za-z&]{1,})\d{1,2}\b", r"\1", body)
    body = re.sub(r"\s+([.,])", r"\1", body)
    body = _SPACE.sub(" ", body).strip(" :–-")
    # Never end the note at an abbreviation or inside a decimal/registration number.
    ends = [m.end() for m in _SENTENCE_END.finditer(body) if m.end() <= 1800]
    if ends and ends[-1] >= 25:
        body = body[:ends[-1]]
    if len(body) < 25:
        return ""
    if len(body) > 1800:
        body = body[:1799].rsplit(" ", 1)[0] + "…"
    return body


def _chapter_start(text: str) -> int:
    """The business chapter, not the contents line that points at it."""
    heading = re.search(r"(?im)^[ \t]*OUR BUSINESS[ \t]*$", text or "")
    if heading:
        return heading.end()
    for match in re.finditer(r"\bOUR BUSINESS\b", text or "", re.I):
        after = text[match.end():match.end() + 30]
        if re.match(r"\s*\.{3,}", after) or re.match(r"\s+STRATEG", after, re.I):
            continue
        if _quoted(text, match.start()):
            continue
        return match.end()
    return -1


def _quoted(text: str, at: int) -> bool:
    """Inside an open quotation mark, so it names a chapter instead of starting it."""
    before = text[max(0, at - 120):at]
    return re.search(r"[“‘][^”’]*$|[\"'][ \t]*$", before) is not None


def _engaged_paragraph(text: str, from_start: bool = False) -> str:
    """The sentence that says what the company does, after the chapter's disclaimer."""
    if from_start:
        window = text or ""
    else:
        start = _chapter_start(text)
        window = text[start:] if start >= 0 else text or ""
    match = re.search(
        rf"([A-Z][^.]{{0,160}}?\b(?:is|are) engaged in the business of\b{_IN_SENTENCE}*\.)",
        window,
        re.I,
    )
    if not match:
        return ""
    sentence = re.sub(r"^(?:overview|our business)\s+", "", match.group(1), flags=re.I).strip()
    opened = re.search(r"\b(?:We|Our Company)\b(?= (?:is|are) engaged\b)", sentence)
    if opened:
        sentence = sentence[opened.start():]
    follow = re.match(rf"\s+((?:Through|Our|The|These|This)\b{_IN_SENTENCE}*\.)", window[match.end():])
    if follow:
        sentence = f"{sentence} {follow.group(1).strip()}"
    sentence = _SPACE.sub(" ", sentence).strip()
    return "" if _poor_business(sentence) else sentence


def _chapter_opening(text: str) -> str:
    """The first paragraph of OUR BUSINESS, including one that opens with Our."""
    start = _chapter_start(text)
    if start < 0:
        return ""
    window = text[start:start + 2500]
    window = re.sub(r"^\s*\d{1,3}\s*", "", window)
    paragraph = _SPACE.sub(" ", window).strip()
    paragraph = re.split(r"\s(?:According to|For a description|For further details)\b", paragraph, maxsplit=1, flags=re.I)[0]
    cleaned = _clean_business(paragraph)
    return "" if _poor_business(cleaned) else cleaned


def _chapter_blurb(text: str) -> str:
    """The first company description after the business-chapter disclaimer."""
    start = _chapter_start(text)
    if start < 0:
        return ""
    window = _SPACE.sub(" ", text[start:start + 8000])
    match = re.search(
        rf"((?:Established|Incorporated|Founded)\b[^.]{{8,120}},\s+we\b{_IN_SENTENCE}*\."
        r"|(?:We|Our Company|The Company) (?:are|is|has grown into|operate|provides?|manufactures?|"
        rf"offers?|designs?|develops?)\b{_IN_SENTENCE}*\.)",
        window,
        re.I,
    )
    if not match:
        return ""
    sentence = match.group(1).strip()
    follow = re.match(rf"\s+((?:We|Our|The|These|This)\b{_IN_SENTENCE}*\.)", window[match.end():])
    if follow and not re.search(r"\b(?:forward-looking|you should|crisil report)\b", follow.group(1), re.I):
        sentence = f"{sentence} {follow.group(1).strip()}"
    sentence = _clean_business(sentence)
    return "" if _poor_business(sentence) else sentence


def _section_end(text: str) -> int:
    """Where the primary-business body starts. A contents entry is not the section."""
    for match in _SECTION.finditer(text or ""):
        after = text[match.end():match.end() + 200]
        if re.search(r"\.{3,}", after[:70]) or _quoted(text, match.start()):
            continue
        if re.match(r"\s*\d{1,3}\b", after) and not re.search(r"[a-h][.)]\s+[A-Z]", after, re.I):
            continue
        return match.end()
    for match in re.finditer(r"\bbusiness overview\b", text or "", re.I):
        after = text[match.end():match.end() + 220]
        before = text[max(0, match.start() - 24):match.start()]
        if re.search(r"\.{3,}", after[:70]):
            continue
        if re.search(r"\b(?:see|on page)\b", before, re.I) or _quoted(text, match.start()):
            continue
        # A column of the industry chapter's table of competitors.
        if re.search(r"\bname of (?:the )?company\s*$|\bcompany name\s*$", before, re.I):
            continue
        if "." in after and re.search(r"\b(?:we|our company)\b", after, re.I):
            return match.end()
    # The business chapter often starts at a bare "Overview", after the disclaimer.
    # The heading is often capitals, and the paragraph can open with the year.
    # Without that chapter an "Overview" belongs to the industry or to a competitor.
    chapter = _chapter_start(text)
    if chapter < 0:
        return -1
    region = text[chapter:]
    offset = chapter
    for match in re.finditer(r"\bOverview\b", region, re.I):
        before = region[max(0, match.start() - 24):match.start()]
        if re.search(r"industry\s*$", before, re.I) or _quoted(region, match.start()):
            continue
        after = region[match.end():match.end() + 180]
        if re.search(r"\.{3,}", after[:70]):
            continue
        if re.match(
            r"\s*(?:We|Our Company|The Company|Established|Incorporated|Founded)\b",
            after,
            re.I,
        ):
            return offset + match.end()
        if re.search(r"\b(?:we are|our company is|the company is)\b", after, re.I):
            return offset + match.end()
        # Alone on its line, the heading can be followed by the company's own name or by a chart note.
        line = region[region.rfind("\n", 0, match.start()) + 1:match.start()]
        if line.strip(" \t0123456789") or not re.match(r"[ \t]*\n", after):
            continue
        opening = _OPENING.search(region, match.end(), match.end() + 1500)
        if opening:
            return offset + opening.start()
    return -1


def _cut_at_heading_line(region: str) -> str:
    """Stop before a heading that the line break still separates from the paragraph."""
    if "\n" not in region:
        return region
    kept: list[str] = []
    seen_sentence = False
    blank = False
    previous_ended = False
    lines = region.split("\n")
    for number, line in enumerate(lines):
        stripped = re.sub(r"[ \t]+", " ", line).strip()
        # A superscript in the paragraph reappears at the foot of the page
        # as "25 The ...". Do not treat ordinary counts or dates as notes.
        if blank and previous_ended and (note := re.match(r"(\d{1,2}) [A-Z]", stripped)):
            if re.search(rf"[A-Za-z]{note[1]}\b", "\n".join(kept)):
                break
        if re.fullmatch(r"\d{1,3}", stripped) and (blank or previous_ended):
            # "June", "30" and ", 2025" can be three lines. That is a date, not a page number.
            if not next((rest.strip() for rest in lines[number + 1:] if rest.strip()), "").startswith((",", "%")):
                continue
        if seen_sentence and re.fullmatch(r"industry served|segment reporting(?: and revenue contribution)?", stripped, re.I):
            break
        if seen_sentence and re.match(r"\d{1,2} (?:According to|The |Our |We )", stripped):
            break
        words = re.findall(r"[A-Za-z]+", stripped)
        # A short heading can sit on the next line with no blank line between.
        # A wrapped sentence is not a heading, and a long heading still needs a blank line.
        short_heading = _is_heading_line(stripped) and 1 <= len(words) <= 4
        if seen_sentence and _is_heading_line(stripped) and (
            blank or _hard_heading(stripped) or (previous_ended and short_heading)
        ):
            break
        kept.append(line)
        if not stripped:
            blank = True
            continue
        blank = False
        previous_ended = stripped.endswith((".", "!", "?"))
        if _SENTENCE_END.search(re.sub(r"^(?:[a-h]|\d{1,2})\.\s+", "", stripped, flags=re.I)):
            seen_sentence = True
    return "\n".join(kept)


def _hard_heading(line: str) -> bool:
    """An outline mark or a short label ending in a colon, not a wrapped sentence."""
    if not line:
        return False
    if line[0] in "➢•":
        return True
    if re.match(r"\(?[a-h][.)]\s+\S", line, re.I):
        return True
    if re.match(r"(?:[1-9]|1[0-2])[.)]\s+\S", line):
        return True
    words = re.findall(r"[A-Za-z]+", line)
    return line.endswith(":") and 1 <= len(words) <= 8 and len(line) <= 80


def _is_heading_line(line: str) -> bool:
    """A schedule heading, not a line of the description that happens to wrap."""
    if not line or len(line) > 160 or line[-1] in ".;,":
        return False
    if re.search(r"\.\s", line) or re.match(r"\(?\s*source\b", line, re.I):
        return False
    if _hard_heading(line):
        return True
    words = re.findall(r"[A-Za-z]+", line)
    if not 2 <= len(words) <= 16 or "," in line:
        return False
    small = {"a", "an", "and", "of", "the", "for", "in", "to", "by", "our", "or", "on", "with"}
    return all(word.lower() in small or word[0].isupper() for word in words)


def _business_body(region: str) -> str:
    marks = sorted(
        [*_OUTLINE.finditer(region), *_COLON_HEADING.finditer(region)],
        key=lambda match: match.start(),
    )
    if not marks:
        return _drop_title(region)
    intro = _drop_title(region[:marks[0].start()])
    if len(intro) >= 25 and _SENTENCE_END.search(intro):
        return intro
    finish = marks[1].start() if len(marks) > 1 else len(region)
    return _drop_title(region[marks[0].end():finish])


def _drop_title(text: str) -> str:
    """Drop the subsection label in front of the first sentence."""
    return _LABEL.sub("", text.strip().lstrip("–-: "), count=1).strip()


def _crore(raw: str, unit: str) -> str:
    value = Decimal(raw.replace(",", ""))
    low = unit.lower()
    if low.startswith("lakh"):
        value /= 100
    elif low.startswith("million"):
        value /= 10
    if value == value.to_integral_value():
        return f"₹{value:,.0f} crore"
    if value >= 100 and value == round(value, 2):
        return f"₹{value:,.2f} crore"
    text = f"{value:,f}".rstrip("0").rstrip(".")
    return f"₹{text} crore"


def _bankers(text: str) -> list[str]:
    """The cover names the managers in the table, and again in sentences that do not.

    The table is the last mention before the registrar that actually contains a firm.
    A parenthetical "formerly known as" is the previous name, not the firm.
    """
    cover = text[:20000]
    registrar = re.search(r"\b(?:re?gistrar to the (?:issue|offer)|name of (?:the )?registrar)\b", cover, re.I)
    table = cover[:registrar.start()] if registrar else cover
    headings = list(re.finditer(r"\b(?:book running lead managers?|details of (?:the )?BRLMs?)\b", table, re.I))
    collected = []
    for heading in headings:
        block = table[heading.end():]
        if re.match(r"\s*in accordance\b", block, re.I):
            continue
        # In a side-by-side table both headings precede the rows; the last firm is the registrar.
        if registrar and re.fullmatch(r"\s*(?:\(BRLMs?\))?\s*", block, re.I):
            rows = re.split(r"\bbid\s*/\s*(?:offer|issue)\b", cover[registrar.end():], 1, flags=re.I)[0]
            rows = re.sub(r"^\s*logo of the BRLM\s+", "", rows, flags=re.I)
            found = _banker_names(rows)[:-1]
        else:
            found = _banker_names(block)
        for name in found:
            if name not in collected:
                collected.append(name)
    if collected:
        return collected
    for heading in reversed(headings):
        block = table[heading.end():]
        if re.match(r"\s*in accordance\b", block, re.I):
            continue
        found = _banker_names(block)
        if found:
            return found
        # A logo-only cell can leave the printed firm elsewhere on the cover.
        # Require an exact domain match, never infer the name from an email.
        for domain in re.findall(r"@([a-z]{6,})\.", block, re.I):
            pattern = rf"\b({domain[:3]}[a-z ]{{1,60}}?) (?:Private )?Limited\b"
            for firm in re.finditer(pattern, cover, re.I):
                if firm[1].replace(" ", "").lower() == domain.lower():
                    return [_bank_name(firm[0])]
    return []


def _banker_names(block: str) -> list[str]:
    found = []
    block = re.sub(
        r"(?i:Contact Person:)\s*[A-Z][A-Za-z.'/-]+\s+[A-Z][A-Za-z.'/-]+"
        r"(?:\s*/\s*[A-Z][A-Za-z.'/-]+(?:\s+[A-Z][A-Za-z.'/-]+)?)?\s*",
        "",
        block,
    )
    for part in re.split(r"E-?mail|[\w.+-]+@[\w.-]+", block, flags=re.I):
        part = re.sub(r"\(\s*(?:formerly|as successor to)\b.*?\)", "", part, flags=re.I)
        part = re.sub(r"^.*\bbook built (?:issue|offer)\b", "", part, flags=re.I)
        names = _BANK.findall(part)
        if not names:
            continue
        # Several managers can share one contact block. Keep each printed firm.
        for raw in names:
            name = _bank_name(raw)
            if name and name not in found:
                found.append(name)
    return found


_SELLER_ROW = re.compile(
    r"(?:(?:(Promoter Group|Promoter|Investors?|Individual|Other|Corporate)\s+)(?:Selling Shareholders?\s+)?"
    r"|Selling Shareholders?\s+)"
    rf"(?:Up to\s+)?({_PLACEHOLDER}|[\d,]+)[*#^]*\s+(?:(?:Equity\s+)?Shares|(?=of face value))"
    r"(?:\s+(?:of|bearing)\s+face\s+value\s+(?:of\s+)?₹\s*[\d,.]+\s+each)?"
    r"(?:.{0,80}?aggregating\s+(?:up(?: to)?|to)\s+₹\s*(\[(?:●|•)\]|[\d,]+(?:\.\d+)?)\s*(?:[\d.]+\s+)?(lakhs?|crores?|millions?))?"
    rf"(?:\s+(?:Negligible\b|Nil\b|\d+\.\d+|N\.A\.|[-–]|{_PLACEHOLDER}|\d+(?!\s+ONE\b))"
    r"(?:[*#^&@$]+|\(\d+\))?(?=\s|$))?",
    re.I,
)
_NAME_CUT = re.compile(
    r"Negligible#?\s+|\bNil\s+|\(?\d+\.\d+\)?#?\s+|\((?:IN )?₹[^)]*\)\s*\*?\s*\^?\s*|#\s+|\*\s*(?=[A-Z])",
    re.I,
)


def _repair_sellers(text: str) -> str:
    """Join a selling-shareholder label that the PDF split across a line."""
    text = re.sub(r"\bupto\b", "up to", text, flags=re.I)
    text = re.sub(r"\bP\s*SS\b", "Promoter Selling Shareholder", text)
    text = re.sub(r"\bO\s*SS\b", "Other Selling Shareholder", text)
    text = re.sub(r"\bI\s*SS\b", "Investor Selling Shareholder", text)
    text = re.sub(r"\bCorporate\s+Promoter\b", "Promoter", text, flags=re.I)
    text = re.sub(r"\bIndividual\s+Promoter\b", "Promoter", text, flags=re.I)
    text = re.sub(r"aggregating up \d+(?:\.\d+)? to ₹", "aggregating up to ₹", text, flags=re.I)
    text = re.sub(r"sharehold\s+er", "shareholder", text, flags=re.I)
    text = re.sub(r"sharehol\s+der", "shareholder", text, flags=re.I)
    text = re.sub(r"shareholder\s+s\b", "shareholders", text, flags=re.I)
    text = re.sub(r"selling\s+sharehol\b", "selling shareholder", text, flags=re.I)
    text = re.sub(r"\bShareholder Selling (?=Up to)", "Selling Shareholder ", text, flags=re.I)
    text = re.sub(r"\bSelling Shareholder (?=Equity Shares of face value)", "Selling Shareholder [●] ", text, flags=re.I)
    if re.search(r"\bISS: Investor Selling Shareholder", text, re.I):
        text = re.sub(r"(?:\(SS\) )?\bISS (?=Up to)", "Investor Selling Shareholder ", text)
    # A page number can split "and acting through its investment manager".
    text = re.sub(
        r"\band\s+(?:[A-Z]{1,3}\s+)?\d{1,2}\s+(?=acting through)",
        "and ",
        text,
        flags=re.I,
    )
    return re.sub(
        r"\bSelling\s+(Up to\s+[\d,]+\s+Equity Shares.{0,140}?)\s+Shareholder\b",
        r"Selling Shareholder \1",
        text,
        flags=re.I,
    )


def _seller_prefix(name: str) -> str:
    """A cover table often numbers the first seller, or marks a footnote with @."""
    name = re.sub(r"^[@*±&%]+\s*", "", name)
    name = re.sub(r"^\(\d{1,2}\)\s*", "", name)
    return re.sub(r"^\d{1,2}[.)]\s+", "", name)


def _seller_name(name: str) -> str:
    """The person or fund, without the column heading or the previous row's amount."""
    name = _SPACE.sub(" ", name).strip(" ,;^#*$")
    name = re.sub(r"\s*\(formerly\b[^)]*$", "", name, flags=re.I)
    name = re.sub(r"^\$+\s*", "", name)
    name = _seller_prefix(name)
    name = re.sub(r"\s*\(\d{1,2}\)\s*$", "", name)
    name = re.sub(
        r"\s+(?:Corporate|Investor|Individual|Other|Promoter Group|Promoter)$",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"(?<=\w)\(\d{1,2}\)$", "", name)
    if re.search(r"equity share|face value|weighted average|cost of acquisition|\bwaca\b", name, re.I):
        name = re.sub(r"^.*\)\s*", "", name)
        name = re.sub(r"\s*\(\d{1,2}\)\s*$", "", name)
        name = re.sub(
            r"^.*\b(?:equity shares?|face value|weighted average|cost of acquisition|waca)\b\s*",
            "",
            name,
            flags=re.I,
        )
    name = re.sub(
        r"^.*aggregating(?:\s+up)?\s+to\s+₹\s*(?:\[●\]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)?\s*(?:(?:Negligible|Nil)\b)?\^?\s*",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"^(?:Negligible|Nil)\s+", "", name, flags=re.I)
    name = _seller_prefix(name)
    name = re.sub(
        r"^to\s+₹\s*(?:\[[^\]]+\]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)?\.?\s*",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(
        r"^aggregating(?:\s+up)?\s+to\s+₹\s*(?:\[[^\]]+\]|[●•]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)?\s*(?:\[[^\]]+\]|[●•])?\s*",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"^[\d,.]+\^\s*", "", name)
    # A page break can leave the previous seller's manager line in front of the next name.
    if re.match(r"^(?:[A-Z]{1,3}\s+)?\d{1,2}\s+acting through\b", name, re.I):
        name = re.sub(r"^.*?\b(?:LLP|Limited)\s+", "", name, flags=re.I)
    name = re.sub(r"\s+and$", "", name, flags=re.I)
    # A row number is one or two digits. 360 ONE is part of the name.
    name = re.sub(r"^\d{1,2}\s+(?=[A-Z])", "", name)
    return re.sub(rf"\s*{_PLACEHOLDER}$", "", name.strip(" ,;^#*@"))


def _sellers(text: str) -> list[str]:
    found = []
    seen = set()
    # Avoid repeating the same sales from later consent and capital schedules.
    cover = re.split(r"\b(?:risks? in relation|general risk)\b", text, 1, flags=re.I)[0]
    text = _repair_sellers(cover)
    amount_column = re.search(r"aggregate amount of offer for sale \(in ₹ (millions?|lakhs?|crores?)\)", text, re.I)

    def add(name: str) -> None:
        name = _SPACE.sub(" ", name).strip(" ,;^#*$")
        name = re.sub(r"^\$+\s*", "", name)
        name = _seller_prefix(name)
        name = re.sub(r"^(?:Negligible|Nil)\s+", "", name)
        name = re.sub(r"^.*\bSELLING SHAREHOLDERS?\s+", "", name, flags=re.I).strip(" ,;^#*$")
        name = re.sub(
            r"\s+(?:Corporate|Investor|Individual|Other|Promoter Group|Promoter)$",
            "",
            name,
            flags=re.I,
        )
        name = re.sub(r"(?<=\w)\(\d{1,2}\)$", "", name)
        key = re.sub(r"\s*\(.*\)$", "", name).lower().rstrip(".")
        if (
            not name
            or name[:1] in ".("
            or "equity shares" in key
            or key in {"limited", "ltd", "llp"}
            or key in {"ltd", "limited", "llp", "llc", "lp", "investor", "promoter", "other", "promoter group", "individual", "dr"}
            or key in seen
        ):
            return
        seen.add(key)
        found.append(name)

    for name in re.findall(
        r"([A-Z][A-Za-z0-9&.,'’\- ]{2,70}?)\s+\((?:the\s+)?[\"“]?Selling Shareholder",
        text,
    ):
        add(name)
    # The name sits immediately before the type, and may contain brackets and lowercase words.
    previous = 0
    for match in _SELLER_ROW.finditer(text):
        shares, amount, unit = match.group(2), match.group(3), match.group(4)
        window = text[previous:match.start()][-500:]
        cuts = list(_NAME_CUT.finditer(window))
        if cuts:
            window = window[cuts[-1].end():]
        earlier = list(
            re.finditer(
                r"(?:Equity\s+)?Shares\b(?:\s+(?:of|bearing)\s+face\s+value\s+(?:of\s+)?₹\s*[\d,.]+\s+each)?"
                r"(?:.{0,50}?aggregating(?:\s+up)?\s+to\s+₹\s*(?:\[●\]|[\d,.]+)\s*(?:lakhs?|crores?|millions?)?)?",
                window,
                re.I,
            )
        )
        if earlier:
            window = window[earlier[-1].end():]
        window = re.sub(r"^.*\bOFFER FOR SALE\b\s*", "", window, flags=re.I)
        window = re.sub(
            r"^(?:(?:of|bearing)\s+face\s+value\s+of\s+₹\s*[\d,.]+\s+each\s*)",
            "",
            window,
            flags=re.I,
        )
        name = _seller_name(window)
        if name.lower() in {"limited", "ltd", "llp"}:
            prior = " ".join(text[max(0, match.start() - 220):match.start()].split())
            recovered = re.search(r"([A-Z][A-Za-z0-9&.,'’()\- ]{2,80}?)\s+" + re.escape(name) + r"\s*$", prior)
            if recovered:
                name = (recovered[1] + " " + name).strip()
        if (match.group(1) or "").lower() == "other" and (not name or "annexure" in name.lower()):
            name = "Other shareholders"
        if amount and unit and not amount.startswith("["):
            detail = _crore(amount, unit)
        elif amount_column and (cell := re.match(r"\s+Up to ([\d,]+(?:\.\d+)?)", text[match.end():], re.I)):
            detail = _crore(cell[1], amount_column[1])
        elif shares.startswith("["):
            detail = "share count not stated"
        else:
            detail = f"up to {shares} shares"
        add(f"{re.sub(r'\(\d{1,2}\)$', '', name)} ({detail})")
        previous = match.end()
    # Loose row patterns are only safe inside the cover's OFS table. Later
    # shareholding and acquisition-cost schedules contain unrelated numbers.
    if not found:
        heading = re.search(
            r"\b(?:details of (?:the )?(?:offer for sale|(?:promoter )?selling shareholders?)"
            r"|name of (?:the )?(?:promoter )?selling shareholders?)\b", text, re.I,
        )
        if not heading:
            return []
        table = re.split(
            r"\b(?:risks? in relation|general risk|as certified by|book running lead|"
            r"summary of the primary business)\b", text[heading.start():], maxsplit=1, flags=re.I,
        )[0]
        # Some covers label only the column, not each seller. Recognise
        # name + optional type + "Up to ... Equity Shares" after the cost header.
        header = re.search(r"\(in ₹(?: per equity share)?\)(?: on a fully diluted basis)?\s*[*#^]*\s*", table, re.I)
        if header:
            rows = table[header.end():]
            for match in re.finditer(
                r"(?:^|\b(?:\d+\.\d+|Nil|N\.A\.?#?)\s+)(?!(?:millions?|lakhs?|crores?)\b)"
                r"([A-Z][\w&.,'’()\-– ]{2,120}?)\s+"
                r"up to ([\d,]+|\[●\]) equity shares\b", rows, re.I,
            ):
                name = _seller_name(match[1])
                if match[2].startswith("["):
                    size = _SIZE.match(rows, match.start(2))
                    if not size or not size["unit"] or size["amount"].startswith("["):
                        continue
                    detail = _crore(size["amount"], size["unit"])
                else:
                    detail = f"up to {match[2]} shares"
                if name:
                    add(f"{re.sub(r'\(\d{1,2}\)$', '', name)} ({detail})")
        if found:
            return found[:30]
        for match in re.finditer(
            r"([A-Z][A-Za-z0-9&.,'’()\-– ]{2,120}?)\s+"
            r"(?:(?:Promoter Group|Promoter|Investor|Individual|Other)\s+(?:Selling Shareholders?\s+)?"
            r"|Selling Shareholder\s+)"
            r"(Up to )?([\d,]+)\b",
            table,
        ):
            name = match.group(1).strip(" ,")
            name = re.split(r"OFFER FOR SALE|SELLING SHAREHOLDERS?", name, flags=re.I)[-1].strip(" ,")
            add(f"{re.sub(r'\(\d{1,2}\)$', '', name)} ({'up to ' if match[2] else ''}{match[3]} shares)")
    return found[:30]


def _partial_sellers(sellers: list[str], ofs: str, text: str) -> bool:
    """Compare like units only. A total share count cannot verify rupee proceeds."""
    if re.search(r"complete list of (?:the )?(?:all )?(?:\d+ )?(?:(?:investor|promoter|other) )?selling shareholders", text, re.I):
        return True
    money = ofs.startswith("₹")
    pattern = r"₹([\d,.]+) crore" if money else r"([\d,]+) (?:equity )?shares"
    total = re.search(pattern, ofs)
    parts = [re.search(pattern, row) for row in sellers]
    if not total or not all(parts):
        return False
    return sum(Decimal(m[1].replace(",", "")) for m in parts) < Decimal(total[1].replace(",", ""))
