"""Loads the accuracy tests and scores answers without using Gemini.

An answer passes only if the right result is in its queries and the right values are in
its text. If only one is there, a person needs to review it. This is cautious on purpose:
correct results can be laid out in ways this code doesn't recognize, and correct SQL can
still be described wrongly.
"""

import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from itertools import permutations
from pathlib import Path
from typing import Any

import pandas as pd

from talk_to_data.agent import Answer
from talk_to_data.database import Database

CASES_PATH = Path(__file__).with_name("cases.toml")

PASS, FAIL, REVIEW = "pass", "fail", "review"


@dataclass(frozen=True)
class Case:
    id: str
    topic: str
    turns: list[str]
    core: bool = False
    sql: str | None = None
    check_sql: str | None = None
    match: list[str] | None = None
    facts: list[str] = field(default_factory=list)
    fact_rows: int = 1
    review: str | None = None


@dataclass(frozen=True)
class Score:
    verdict: str
    reasons: list[str]


def load_cases(path: Path = CASES_PATH) -> list[Case]:
    cases = [Case(**values) for values in tomllib.loads(path.read_text())["case"]]
    repeated = [id for id, count in Counter(case.id for case in cases).items() if count > 1]
    if repeated:
        raise ValueError(f"Repeated case IDs: {repeated}")
    for case in cases:
        if not case.turns:
            raise ValueError(f"{case.id}: needs a question")
        if bool(case.sql) != bool(case.check_sql) or bool(case.sql) != bool(case.facts):
            raise ValueError(f"{case.id}: sql, check_sql and facts must be used together")
        if not case.sql and not case.review:
            raise ValueError(f"{case.id}: needs sql or review")
    return cases


def check_case(case: Case, database: Database) -> str | None:
    """Return what's wrong with a case's correct SQL, or None if it's fine."""
    expected, check = database.query(case.sql), database.query(case.check_sql)
    if expected.truncated or check.truncated:
        return "a result was cut off"
    data = expected.data
    if data.empty or data.isna().any().any():
        return "the result is empty or has missing values"
    missing = {*(case.match or []), *case.facts} - set(data.columns)
    if missing:
        return f"columns not found: {sorted(missing)}"
    if len(data) < case.fact_rows:
        return f"fact_rows is {case.fact_rows}, but there are only {len(data)} rows"
    if list(data.columns) != list(check.data.columns):
        return "sql and check_sql have different columns"
    if not tables_match(data, check.data, list(data.columns), exact_columns=True):
        return "sql and check_sql give different results"
    return None


def score(case: Case, answer: Answer, expected: pd.DataFrame | None) -> Score:
    if expected is None:
        return Score(REVIEW, ["A person must review this one."])

    columns = case.match or list(expected.columns)
    results = [run.result for run in answer.queries if run.result and not run.result.truncated]
    result_found = any(tables_match(expected, result.data, columns) for result in results)
    missing = missing_facts(expected.head(case.fact_rows)[case.facts], answer.text)

    reasons = []
    if not result_found:
        reasons.append("None of its query results match the correct result.")
    if missing:
        reasons.append(f"Not found in the written answer: {', '.join(missing)}.")
    if answer.incomplete:
        reasons.append("The answer was cut off.")

    if not reasons:
        return Score(PASS, [])
    if not result_found and missing:
        return Score(FAIL, reasons)
    return Score(REVIEW, reasons)


# ---------------------------------------------------------------- Query results


def tables_match(
    expected: pd.DataFrame, actual: pd.DataFrame, columns: list[str], exact_columns: bool = False
) -> bool:
    """Compare rows, ignoring row order, column order, column names and extra columns."""
    if len(expected) != len(actual):
        return False
    wanted = [expected[column].tolist() for column in columns]
    percent = [column.endswith("_pct") for column in columns]
    if exact_columns:
        choices = [tuple(actual[column].tolist() for column in columns)]
    else:
        # Only try columns that could hold each expected column's values.
        available = [actual[column].tolist() for column in actual.columns]
        possible = [
            {i for i, values in enumerate(available) if same_values(column, values, is_percent)}
            for column, is_percent in zip(wanted, percent)
        ]
        if not all(possible):
            return False
        candidates = sorted(set().union(*possible))
        choices = [
            tuple(available[i] for i in chosen)
            for chosen in permutations(candidates, len(columns))
            if all(i in allowed for i, allowed in zip(chosen, possible))
        ]
    return any(
        same_rows(list(zip(*wanted)), list(zip(*chosen)), percent) for chosen in choices
    )


def same_values(expected: list[Any], actual: list[Any], is_percent: bool) -> bool:
    return same_rows([(v,) for v in expected], [(v,) for v in actual], [is_percent])


def same_rows(expected: list[tuple], actual: list[tuple], percent: list[bool]) -> bool:
    """Pair each expected row with a different actual row."""
    remaining = list(actual)
    for row in expected:
        for index, other in enumerate(remaining):
            if all(same_value(*values) for values in zip(row, other, percent)):
                del remaining[index]
                break
        else:
            return False
    return not remaining


def same_value(expected: Any, actual: Any, is_percent: bool = False) -> bool:
    wanted, found = to_number(expected), to_number(actual)
    if wanted is None or found is None:
        return wanted is found and to_label(expected) == to_label(actual)
    if is_percent:  # 5.3 and 0.053 can both mean 5.3%.
        return min(abs(found - wanted), abs(found * 100 - wanted)) <= 0.051
    if wanted.is_integer():
        return found == wanted
    return abs(found - wanted) <= max(0.011, abs(wanted) * 1e-6)


def to_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool) or pd.isna(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def to_label(value: Any) -> str:
    """Make labels easy to compare. A missing value is the same as Unknown."""
    if value is None or pd.isna(value):
        return "unknown"
    return " ".join(re.findall(r"\w+", str(value).lower()))


# ---------------------------------------------------------------- Written answers

NUMBER = re.compile(
    r"(?<![\w.])(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"(?:\s*(?P<unit>%|percent\b|thousand\b|million\b|billion\b|[KMB]\b))?",
    re.IGNORECASE,
)
MULTIPLIERS = {
    "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9,
}  # fmt: skip


def missing_facts(expected: pd.DataFrame, text: str) -> list[str]:
    numbers = [read_number(match) for match in NUMBER.finditer(text)]
    words = f" {to_label(text.replace('*', ' ').replace('_', ' '))} "
    missing = []
    for row in expected.itertuples(index=False):
        for column, value in zip(expected.columns, row):
            number = to_number(value)
            if number is None:
                found = f" {to_label(value)} " in words
                shown = str(value)
            else:
                is_percent = column.endswith("_pct")
                found = any(says(number, is_percent, *said) for said in numbers)
                shown = f"{number:,.2f}".removesuffix(".00") + ("%" if is_percent else "")
            if not found and shown not in missing:
                missing.append(shown)
    return missing


def read_number(match: re.Match) -> tuple[float, float, bool]:
    """Return a written number, how much rounding could change it, and if it's a percentage."""
    digits = match["digits"].rstrip(",").replace(",", "")
    unit = (match["unit"] or "").lower()
    multiplier = MULTIPLIERS.get(unit, 1)
    decimals = len(digits.partition(".")[2])
    return float(digits) * multiplier, 0.5 * 10**-decimals * multiplier, unit in ("%", "percent")


def says(
    expected: float, is_percent: bool, said: float, rounding: float, said_percent: bool
) -> bool:
    """Whether a written number is the expected value, allowing for rounding.

    The sign is ignored because "a loss of $5M" and "-$5M" mean the same thing.
    """
    if is_percent != said_percent:
        return False
    expected = abs(expected)
    if abs(said - expected) > rounding + 1e-6:
        return False
    # Rounding that hides too much isn't specific enough, such as $2M for $1.6M.
    return is_percent and rounding <= 0.051 or abs(said - expected) <= expected * 0.01
