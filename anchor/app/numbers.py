def indian(value: int | float) -> str:
    """Group digits the way Indian filings do: 12,34,567."""
    sign = "-" if value < 0 else ""
    text = str(abs(int(round(value))))
    if len(text) <= 3:
        return sign + text
    tail, head = text[-3:], text[:-3]
    groups: list[str] = []
    while head:
        groups.append(head[-2:])
        head = head[:-2]
    return sign + ",".join(reversed(groups)) + "," + tail


def inr(amount: int | float) -> str:
    return "₹" + indian(amount)


def crore(amount: float) -> str:
    return f"₹{amount:,.2f} crore"


def rupees_to_crore(amount: float, unit: str) -> float:
    unit = unit.lower()
    if unit in {"crore", "cr"}:
        return amount
    if unit == "million":
        return amount / 10
    if unit == "lakh":
        return amount / 100
    raise ValueError(unit)
