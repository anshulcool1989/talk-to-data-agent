"""Checks that the numbers in an answer appear in its query results.

Gemini sometimes works out totals, shares and averages in its head and gets them wrong.
This finds numbers in the answer that don't match any query result, the question or the
data notes, even after rounding, so Gemini can be asked to check them.

It can't tell which label a number belongs to, and it doesn't check words such as
"highest" or "grew". A number that matches is not proven right, and a correct number
can be flagged if it was worked out without a query.
"""

import math
import re
from bisect import bisect_left
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Any

NUMBER = re.compile(
    r"(?<![\w.,])(?P<dollar>\$)?(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s?(?P<unit>%|percent\b|thousand\b|million\b|billion\b|[KMB]\b))?(?![\w])",
    re.IGNORECASE,
)
# Dates and times aren't figures, so remove them before looking for numbers.
DATES_AND_TIMES = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}:\d{2}(?::\d{2})?\b")
MULTIPLIERS = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
# A bare number may be written in thousands, millions or billions, such as a table
# headed "Revenue ($M)".
SCALES = (1, 1e3, 1e6, 1e9)


class Written:
    """A number as written in the text."""

    def __init__(self, match: re.Match):
        self.text = match.group(0).strip().rstrip(",")
        digits = match["digits"].rstrip(",")
        unit = (match["unit"] or "").lower()
        self.value = float(digits.replace(",", ""))
        self.percent = unit in ("%", "percent")
        self.has_unit = bool(unit) or bool(match["dollar"])
        self.multiplier = MULTIPLIERS.get(unit, 1)
        whole, _, decimals = digits.replace(",", "").partition(".")
        if decimals:
            self.rounding = 0.5 * 10 ** -len(decimals)
        else:
            # "600,000" may be rounded to the nearest 100,000.
            zeros = len(whole) - len(whole.rstrip("0"))
            self.rounding = 0.5 * 10 ** min(zeros, len(whole) - 1)
        self.is_figure = (
            self.has_unit
            or bool(decimals)
            or (self.value >= 100 and not (1900 <= self.value <= 2100 and "," not in digits))
        )


def written_numbers(text: str) -> list[Written]:
    text = DATES_AND_TIMES.sub(" ", text.replace("**", "").replace("\\$", "$"))
    return [Written(match) for match in NUMBER.finditer(text)]


def known_values(cells: Iterable[Any], texts: Iterable[str] = ()) -> list[float]:
    """Every number in the query results and other trusted text, sorted, without signs."""
    values = set()
    for cell in cells:
        if isinstance(cell, bool) or cell is None:
            continue
        if isinstance(cell, (int, float, Decimal)):
            number = float(cell)
            if math.isfinite(number):
                values.add(abs(number))
        elif isinstance(cell, str):
            values.update(abs(n.value * n.multiplier) for n in written_numbers(cell))
        elif not isinstance(cell, (date, datetime)):
            values.update(abs(n.value * n.multiplier) for n in written_numbers(str(cell)))
    for text in texts:
        values.update(abs(n.value * n.multiplier) for n in written_numbers(text))
    return sorted(values)


def unsupported_numbers(text: str, known: list[float]) -> list[str]:
    """Numbers in the text that don't match a known value, allowing for rounding."""
    missing = []
    for number in written_numbers(text):
        if not number.is_figure or matches(number, known):
            continue
        if number.text not in missing:
            missing.append(number.text)
    return missing


def matches(number: Written, known: list[float]) -> bool:
    if number.percent:
        # 5.3% can be stored as 5.3 or 0.053.
        candidates = [(number.value, number.rounding), (number.value / 100, number.rounding / 100)]
    elif number.multiplier != 1:
        candidates = [(number.value * number.multiplier, number.rounding * number.multiplier)]
    else:
        candidates = [(number.value * s, number.rounding * s) for s in SCALES]
    return any(near(known, value, rounding) for value, rounding in candidates)


def near(known: list[float], value: float, rounding: float) -> bool:
    tolerance = rounding + 1e-9 * max(1.0, value)
    index = bisect_left(known, value - tolerance)
    return index < len(known) and known[index] <= value + tolerance
