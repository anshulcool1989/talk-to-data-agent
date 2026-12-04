"""Tests for the accuracy scoring. These don't use Gemini."""

import json
from types import SimpleNamespace

import pandas as pd
import pytest

from evals.run import LimitedClient, RequestLimitReached, ask
from evals.scoring import (
    FAIL, PASS, REVIEW, Case, check_case, load_cases, missing_facts, score, tables_match,
)  # fmt: skip
from talk_to_data.agent import AgentError, Answer, QueryRun
from talk_to_data.config import ROOT
from talk_to_data.database import DuckDBDatabase, QueryResult

SAMPLE = ROOT / "data" / "tpcds.duckdb"
TOTALS = pd.DataFrame({"region": ["North", "South"], "total": [30.5, 5.0]})
CASE = Case(
    id="totals", topic="test", turns=["Totals?"], facts=["region", "total"], fact_rows=2,
    sql="SELECT region, sum(amount) AS total FROM sales WHERE region IS NOT NULL GROUP BY 1 ORDER BY 1",
    check_sql="SELECT region, sum(amount) AS total FROM sales GROUP BY 1 HAVING region IS NOT NULL",
)  # fmt: skip
GOOD_TEXT = "North had $30.50 and South had $5."


def answer(text, data, truncated=False, incomplete=False):
    result = QueryResult("SELECT", data, truncated)
    return Answer(text, [QueryRun("q1", "Test", "SELECT", result)], incomplete=incomplete)


# ---------------------------------------------------------------- Cases


def test_cases_are_valid():
    cases = load_cases()
    assert 30 <= len(cases) <= 40
    assert sum(case.core for case in cases) == 5


@pytest.mark.skipif(not SAMPLE.is_file(), reason="needs the sample database")
@pytest.mark.parametrize("case", [c for c in load_cases() if c.sql], ids=lambda c: c.id)
def test_correct_sql_gives_the_same_result_both_ways(case):
    assert check_case(case, DuckDBDatabase(SAMPLE)) is None


def test_check_finds_different_results(database):
    assert check_case(CASE, database) is None
    wrong = Case(**{**vars(CASE), "check_sql": "SELECT 'North' AS region, 1 AS total"})
    assert "different results" in check_case(wrong, database)


# ---------------------------------------------------------------- Query results


def test_matches_results_in_a_different_layout():
    actual = pd.DataFrame({"extra": [1, 2], "Sum": [5.0, 30.5], "Place": ["south", "NORTH"]})
    assert tables_match(TOTALS, actual, ["region", "total"])


@pytest.mark.parametrize(
    "actual",
    [
        pd.DataFrame({"region": ["North", "South"], "total": [5.0, 30.5]}),  # Wrong way round.
        pd.DataFrame({"region": ["North", "South"], "total": [61.0, 10.0]}),  # Counted twice.
        pd.DataFrame({"region": ["North"], "total": [30.5]}),  # Missing a row.
        pd.DataFrame({"region": ["North", "South", "East"], "total": [30.5, 5.0, 1.0]}),
        pd.DataFrame({"region": ["North", "South"]}),  # Missing a column.
    ],
)
def test_does_not_match_wrong_results(actual):
    assert not tables_match(TOTALS, actual, ["region", "total"])


def test_matches_percentages_and_unknown_labels():
    expected = pd.DataFrame({"kind": ["Unknown", "A"], "rate_pct": [5.34, -12.56]})
    as_fraction = pd.DataFrame({"kind": [None, "A"], "rate": [0.0534, -0.1256]})
    assert tables_match(expected, as_fraction, ["kind", "rate_pct"])
    wrong = pd.DataFrame({"kind": [None, "A"], "rate": [0.0634, -0.1256]})
    assert not tables_match(expected, wrong, ["kind", "rate_pct"])


# ---------------------------------------------------------------- Written answers


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (210006777.31, "Revenue was **$210.0M**."),
        (210006777.31, "Revenue was $210,006,777.31, up on 2001."),
        (210006777.31, "about 210 million dollars"),
        (-228800000.0, "a loss of $228.8M"),
        (128, "128 customers"),
    ],
)
def test_finds_rounded_numbers(value, text):
    assert missing_facts(pd.DataFrame({"value": [value]}), text) == []


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (210006777.31, "Revenue was $211.0M."),
        (210006777.31, "Revenue was $210.0K."),
        (1600000.0, "about $2M"),  # Rounded too much.
        (128, "1,128 customers"),
        (128, "128% growth"),
        (5.0, "product A5 and version 1.5"),
    ],
)
def test_does_not_accept_wrong_numbers(value, text):
    assert missing_facts(pd.DataFrame({"value": [value]}), text)


def test_checks_percentages_and_whole_words():
    rates = pd.DataFrame({"rate_pct": [5.0743]})
    assert missing_facts(rates, "The rate was 5.1%.") == []
    assert missing_facts(rates, "The rate was 5.1.") == ["5.07%"]
    assert missing_facts(rates, "The rate was 5.2%.") == ["5.07%"]
    assert missing_facts(pd.DataFrame({"category": ["Men"]}), "**Women** led.") == ["Men"]


# ---------------------------------------------------------------- Scores


def test_passes_only_when_the_result_and_text_are_both_right():
    wrong = TOTALS.assign(total=[1.0, 2.0])
    assert score(CASE, answer(GOOD_TEXT, TOTALS), TOTALS).verdict == PASS
    assert score(CASE, answer(GOOD_TEXT, wrong), TOTALS).verdict == REVIEW
    assert score(CASE, answer("North had $99.", TOTALS), TOTALS).verdict == REVIEW
    assert score(CASE, answer("North had $99.", wrong), TOTALS).verdict == FAIL
    assert score(CASE, answer(GOOD_TEXT, TOTALS, truncated=True), TOTALS).verdict == REVIEW
    assert score(CASE, answer(GOOD_TEXT, TOTALS, incomplete=True), TOTALS).verdict == REVIEW
    assert score(CASE, answer("Anything", TOTALS), None).verdict == REVIEW


# ---------------------------------------------------------------- Runs


class FakeGemini:
    """Replies with the right query, then the right answer. Can fail on one call."""

    def __init__(self, fail_on=None):
        self.interactions, self.calls, self.fail_on = self, 0, fail_on

    def create(self, **arguments):
        self.calls += 1
        if self.calls == self.fail_on:
            error = RuntimeError("Too many requests")
            error.status_code = 429
            raise error
        if any(
            isinstance(step, dict) and step["type"] == "function_result"
            for step in arguments["input"]
        ):
            return SimpleNamespace(
                status="completed", output_text=GOOD_TEXT, steps=[SimpleNamespace(type="model_output")]
            )
        call = SimpleNamespace(
            type="function_call", id="c", name="run_sql", arguments={"purpose": "Totals", "sql": CASE.sql}
        )
        return SimpleNamespace(status="requires_action", output_text="", steps=[call])


SECOND = Case(**{**vars(CASE), "id": "second"})
CASES = [CASE, SECOND]


def run_cases(gemini, limit, database, path, notes=""):
    ask(CASES, CASES, database, LimitedClient(gemini, limit), "model", notes, path)
    return json.loads(path.read_text())["results"]


def test_stops_at_the_limit_and_continues_later(database, tmp_path):
    path, gemini = tmp_path / "results" / "run.json", FakeGemini()
    results = run_cases(gemini, 3, database, path)
    assert gemini.calls == 3  # Two for the first test, and one for the unfinished second test.
    assert {id: result["verdict"] for id, result in results.items()} == {"totals": PASS}
    assert results["totals"]["calls"] == 2

    results = run_cases(gemini, 2, database, path)
    assert gemini.calls == 5  # The first test isn't run again.
    assert list(results) == ["totals", "second"]


def test_gemini_errors_stop_the_run_without_a_score(database, tmp_path):
    path, gemini = tmp_path / "run.json", FakeGemini(fail_on=3)
    assert list(run_cases(gemini, 10, database, path)) == ["totals"]
    assert gemini.calls == 3


def test_does_not_mix_different_versions(database, tmp_path):
    path = tmp_path / "run.json"
    run_cases(FakeGemini(), 10, database, path)
    with pytest.raises(SystemExit, match="new --run name"):
        run_cases(FakeGemini(), 10, database, path, notes="Changed")


def test_limit_of_zero_sends_nothing():
    gemini = FakeGemini()
    with pytest.raises(RequestLimitReached):
        LimitedClient(gemini, 0).create()
    assert gemini.calls == 0 and not issubclass(RequestLimitReached, AgentError)
