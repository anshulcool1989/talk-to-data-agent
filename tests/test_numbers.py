from decimal import Decimal

import pytest

from talk_to_data.numbers import known_values, unsupported_numbers

RESULTS = [
    Decimal("102038128.86"), 1427652, 0.0507, 55.66, 601044.87, 128, 30001, 40000,
    -44586125.95, 6460000.0, 425541.48, "1001-5000", None, True,
]  # fmt: skip


def check(text, cells=RESULTS, texts=()):
    return unsupported_numbers(text, known_values(cells, texts))


@pytest.mark.parametrize(
    "text",
    [
        "Revenue was $102.0M, or $102,038,128.86.",
        "Catalog sold 1.4M units (1,427,652).",
        "The return rate was 5.1%, and the share was 55.7%.",
        "Texas made nearly $600,000 more.",
        "128 customers bought from every channel.",
        "Households earning $30,001–$40,000 spent the most.",
        "Profit was -$44.6M.",
        "December was highest at **$6.46M**.",
        "| Store | 102.0 |",  # A table in millions
        "In 2002, sales peaked at 17:00 on 2002-12-26 in Q4, for 3 categories.",
        "The 1001-5000 band is shown.",
    ],
)
def test_accepts_numbers_from_the_results(text):
    assert check(text) == []


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("Revenue was $102.1M.", ["$102.1M"]),
        ("Store sold about 57% of units.", ["57%"]),
        ("The second half averaged $4.12M a month.", ["$4.12M"]),
        ("Average stock was 425,541.4 units.", ["425,541.4"]),
        ("Totals ranged from $209.8M to $209.8M.", ["$209.8M"]),
    ],
)
def test_flags_numbers_not_in_the_results(text, flagged):
    assert check(text) == flagged


def test_accepts_numbers_from_the_question_and_notes():
    texts = ["How much was sold in the top 250 stores?", "12,926 store lines have no date."]
    assert check("Of the top 250, 12,926 lines have no date.", [], texts) == []
    assert check("Of the top 250, 12,926 lines have no date.", []) == ["250", "12,926"]
