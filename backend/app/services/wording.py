"""Numbers, dates and amounts written the same way on every screen."""

from datetime import date
from decimal import Decimal


def plural(count: int, word: str, many: str | None = None) -> str:
    """'1 task', '3 tasks', '2 entries' with many='entries'."""
    return f"{count} {word if count == 1 else many or word + 's'}"


def day_text(value: date) -> str:
    """'Wed 16 Dec 2026'. strftime's %-d does not work on Windows, so the day is written by hand."""
    return f"{value:%a} {value.day} {value:%b %Y}"


def _indian_groups(whole: str) -> str:
    """12345678 -> 1,23,45,678, as amounts are written in India."""
    if len(whole) <= 3:
        return whole
    head, tail = whole[:-3], whole[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(([head] if head else []) + pairs + [tail])


def amount_text(currency: str, value: Decimal | float | int | str) -> str:
    """'₹13,249.50' for rupees, 'USD 1,200.00' for others, with a real minus sign for amounts below zero."""
    number = Decimal(str(value)).quantize(Decimal("0.01"))
    sign = "−" if number < 0 else ""
    whole, cents = f"{abs(number):.2f}".split(".")
    if currency == "INR":
        return f"{sign}₹{_indian_groups(whole)}.{cents}"
    return f"{sign}{currency} {int(whole):,}.{cents}"
