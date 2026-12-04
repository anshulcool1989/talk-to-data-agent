"""Check or run the accuracy tests. See evals/README.md.

    uv run python -m evals.run check                    Check the correct SQL. Doesn't use Gemini.
    uv run python -m evals.run ask --max-requests 15    Ask Gemini. Uses your quota.
    uv run python -m evals.run report                   Show the results so far.
    uv run python -m evals.run mark CASE_ID pass|fail   Record your review.
"""

import argparse
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from evals.scoring import FAIL, PASS, REVIEW, Case, check_case, load_cases, score
from talk_to_data.agent import TOOLS, AgentError, Answer, DataAgent, create_client
from talk_to_data.config import load_settings
from talk_to_data.database import Database, DuckDBDatabase, QueryError

RESULTS_DIR = Path(__file__).with_name("results")


class RequestLimitReached(Exception):
    """The run's request limit has been used up."""


class LimitedClient:
    """Counts Gemini calls and stops before going over a limit.

    Use a client with retries turned off, so that each call is one request.
    """

    def __init__(self, client: Any, max_requests: int):
        self.interactions = self
        self.calls = 0
        self._client = client
        self._max_requests = max_requests

    def create(self, **arguments: Any) -> Any:
        if self.calls >= self._max_requests:
            raise RequestLimitReached
        self.calls += 1
        return self._client.interactions.create(**arguments)


def check(cases: list[Case], database: Database) -> bool:
    problems = 0
    for case in cases:
        if not case.sql:
            print(f"review  {case.id}")
            continue
        try:
            problem = check_case(case, database)
        except QueryError as error:
            problem = str(error)
        problems += bool(problem)
        print(f"WRONG   {case.id}: {problem}" if problem else f"ok      {case.id}")
    with_sql = sum(bool(case.sql) for case in cases)
    print(
        f"\n{with_sql - problems} of {with_sql} correct answers checked. "
        f"{len(cases) - with_sql} more tests need a person to review them."
    )
    return not problems


def fingerprint(model: str, agent: DataAgent, cases: list[Case]) -> str:
    """Changes when the model, prompt, tools, data notes, schema or tests change."""
    content = [model, agent._instructions, TOOLS, [vars(case) for case in cases]]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()[:12]


def ask(
    cases: list[Case],
    selected: list[Case],
    database: Database,
    client: LimitedClient,
    model: str,
    notes: str,
    path: Path,
) -> None:
    """Run the selected tests that have no result yet, saving after each one."""

    def new_agent() -> DataAgent:
        return DataAgent(client, model, database, notes)

    version = fingerprint(model, new_agent(), cases)
    run = load_run(path) or {"model": model, "version": version, "results": {}}
    if run["version"] != version:
        raise SystemExit(
            "The model, prompt, data notes, database structure or tests have changed since "
            "this run started. Use a new --run name so the results don't get mixed."
        )

    for case in selected:
        if case.id in run["results"]:
            continue
        agent, answer, calls = new_agent(), Answer(), client.calls
        try:
            expected = database.query(case.sql).data if case.sql else None
            for question in case.turns:
                answer = agent.ask(question)
            result = score(case, answer, expected)
            verdict, reasons = result.verdict, result.reasons
        except RequestLimitReached:
            print(f"Stopped at the request limit during {case.id}, which wasn't scored.")
            break
        except AgentError as error:
            if error.__cause__ is not None:
                # It's a Gemini problem, such as a usage limit, not a wrong answer.
                print(f"Stopped during {case.id}, which wasn't scored. {error}")
                break
            verdict, reasons, answer = FAIL, [str(error)], Answer()

        run["results"][case.id] = {
            "verdict": verdict,
            "reasons": reasons,
            "answer": answer.text,
            "unverified": answer.unverified,
            "queries": [{"sql": query.sql, "error": query.error} for query in answer.queries],
            "calls": client.calls - calls,
            "time": datetime.now().isoformat(timespec="seconds"),
        }
        save_run(path, run)
        print(f"{verdict:7} {case.id}")
    print(f"\nGemini requests sent: {client.calls}")


def report(cases: list[Case], run: dict[str, Any]) -> None:
    results = run["results"]
    verdicts = {id: result.get("person") or result["verdict"] for id, result in results.items()}
    for case in cases:
        if case.id not in results or verdicts[case.id] == PASS:
            continue
        result = results[case.id]
        print(f"=== {verdicts[case.id].upper()}: {case.id} ({case.topic})")
        print("Question:", " > ".join(case.turns))
        for reason in result["reasons"]:
            print("Why:", reason)
        print("Answer:", result["answer"] or "(none)")
        if result.get("unverified"):
            print("Numbers the app couldn't match:", ", ".join(result["unverified"]))
        for query in result["queries"]:
            print("SQL:", query["sql"])
        print()

    unchecked = [
        case for case in cases
        if case.review and verdicts.get(case.id) in (PASS, REVIEW) and not results[case.id].get("person")
    ]  # fmt: skip
    if unchecked:
        print("=== Please check these, then record each one with `mark`:")
        for case in unchecked:
            print(f"- {case.id} ({verdicts[case.id]}): {case.review}")
            if verdicts[case.id] == PASS:
                print(f"  Answer: {results[case.id]['answer']}")
        print()

    count = {verdict: list(verdicts.values()).count(verdict) for verdict in (PASS, FAIL, REVIEW)}
    print(f"Model: {run['model']}")
    print(f"Scored: {len(results)} of {len(cases)} tests")
    print(f"Pass: {count[PASS]}   Fail: {count[FAIL]}   Needs review: {count[REVIEW]}")
    if unchecked:
        print("This score isn't final until you've checked the tests listed above.")
    elif count[REVIEW]:
        print("This score isn't final until you've reviewed the rest.")
    elif results:
        print(f"Accuracy: {count[PASS] / len(results):.0%} of scored tests")


def load_run(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text()) if path.is_file() else None


def save_run(path: Path, run: dict[str, Any]) -> None:
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(run, indent=2))
    temporary.replace(path)  # Stopping partway through can't damage saved results.


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m evals.run", description="Check or run the accuracy tests."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the correct SQL; doesn't use Gemini")
    ask_parser = commands.add_parser("ask", help="run tests with Gemini; uses your quota")
    ask_parser.add_argument(
        "--max-requests", type=int, required=True, help="the most requests to send"
    )
    ask_parser.add_argument("--all", action="store_true", help="run all tests, not just the core set")
    ask_parser.add_argument("--only", nargs="+", metavar="CASE_ID", help="run only these tests")
    report_parser = commands.add_parser("report", help="show the results so far")
    mark_parser = commands.add_parser("mark", help="record your review of an answer")
    mark_parser.add_argument("case_id")
    mark_parser.add_argument("verdict", choices=[PASS, FAIL])
    for subparser in (ask_parser, report_parser, mark_parser):
        subparser.add_argument("--run", default="baseline", help="name of the results file")
    options = parser.parse_args()

    cases = load_cases()
    settings = load_settings()
    if options.command == "check":
        database = DuckDBDatabase(settings.database_path, settings.max_rows, settings.query_timeout)
        raise SystemExit(0 if check(cases, database) else 1)

    if not re.fullmatch(r"[\w-]+", options.run):
        parser.error("--run can only use letters, numbers, - and _")
    path = RESULTS_DIR / f"{options.run}.json"

    if options.command == "ask":
        if not settings.api_key:
            parser.error("set GEMINI_API_KEY in .env first")
        unknown = set(options.only or []) - {case.id for case in cases}
        if unknown:
            parser.error(f"unknown tests: {', '.join(sorted(unknown))}")
        selected = [
            case for case in cases
            if (case.id in options.only if options.only else options.all or case.core)
        ]  # fmt: skip
        database = DuckDBDatabase(settings.database_path, settings.max_rows, settings.query_timeout)
        notes = settings.notes_path.read_text() if settings.notes_path.is_file() else ""
        # Retries are off, so one call is one request and the limit is exact.
        client = LimitedClient(create_client(settings.api_key, attempts=1), options.max_requests)
        ask(cases, selected, database, client, settings.model, notes, path)
        return

    run = load_run(path)
    if run is None:
        parser.error(f"there are no results for the run {options.run!r} yet")
    if options.command == "mark":
        if options.case_id not in run["results"]:
            parser.error(f"{options.case_id!r} has no result in this run")
        run["results"][options.case_id]["person"] = options.verdict
        save_run(path, run)
        print(f"Recorded {options.verdict} for {options.case_id}.")
    else:
        report(cases, run)


if __name__ == "__main__":
    main()
