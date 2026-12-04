"""Runs the agent with the real Gemini SDK and a fake Gemini server."""

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from google import genai

from talk_to_data import agent as agent_module
from talk_to_data.agent import MAX_ROUNDS, AgentError, DataAgent, create_client
from talk_to_data.charts import build_chart

SIGNATURE = "c2lnbmF0dXJlLWJ5dGVz"
TOTALS_SQL = "SELECT region, sum(amount) AS total FROM sales GROUP BY region ORDER BY total"


def thought():
    return {"type": "thought", "signature": SIGNATURE}


def call(id, name, **arguments):
    return {"type": "function_call", "id": id, "name": name, "arguments": arguments}


def text(value):
    return {"type": "model_output", "content": [{"type": "text", "text": value}]}


def reply(*steps, status=None):
    has_calls = any(step["type"] == "function_call" for step in steps)
    return 200, {
        "id": "interaction",
        "model": "gemini-4-hydrogen",
        "status": status or ("requires_action" if has_calls else "completed"),
        "steps": list(steps),
    }


@pytest.fixture
def gemini():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.server.requests.append(json.loads(body))
            replies = self.server.replies
            status, payload = replies.pop(0) if len(replies) > 1 else replies[0]
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.requests, server.replies = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def agent(gemini, database):
    client = create_client("fake", f"http://127.0.0.1:{gemini.server_port}")
    return DataAgent(client, "gemini-4-hydrogen", database, "Use amount for revenue.")


def results(request):
    return [step for step in request["input"] if step["type"] == "function_result"]


def output(step):
    return json.loads(step["result"][0]["text"])


def test_runs_queries_shows_charts_and_remembers_the_conversation(agent, gemini):
    gemini.replies = [
        reply(thought(), call("c1", "run_sql", purpose="Total by region", sql=TOTALS_SQL)),
        reply(
            call("c2", "show_chart", query_id="q1", chart_type="bar", x="region", y="total", title="Sales")
        ),
        reply(text("North leads with $30.50.")),
        reply(text("Yes.")),
    ]
    progress = []
    answer = agent.ask("Which region sold the most?", progress.append)

    assert answer.text == "North leads with $30.50."
    assert progress == ["Total by region"]
    assert build_chart(answer.charts[0], answer.queries[0].result.data).to_dict()

    first, second = gemini.requests[:2]
    assert first["store"] is False
    assert [tool["name"] for tool in first["tools"]] == ["run_sql", "show_chart"]
    assert "Use amount for revenue." in first["system_instruction"]
    assert "sales (4 rows)" in first["system_instruction"]

    # Gemini's own steps must be sent back unchanged.
    assert second["input"][1] == thought()
    assert second["input"][2] == call("c1", "run_sql", purpose="Total by region", sql=TOTALS_SQL)
    sent = results(second)[0]
    assert (sent["call_id"], sent["name"]) == ("c1", "run_sql")
    rows = output(sent)["rows"]
    assert ["North", 30.5] in rows and [None, None] in rows

    agent.ask("Are you sure?")
    follow_up = gemini.requests[-1]["input"]
    assert [step["type"] for step in follow_up] == [
        "user_input", "thought", "function_call", "function_result",
        "function_call", "function_result", "model_output", "user_input",
    ]
    assert follow_up[1]["signature"] == SIGNATURE


def test_sends_errors_back_so_the_model_can_fix_them(agent, gemini):
    gemini.replies = [
        reply(
            call("c1", "run_sql", purpose="Bad", sql="DROP TABLE sales"),
            call("c2", "run_sql", purpose="No SQL"),
            call("c3", "show_chart", query_id="q1", chart_type="bar", x="a", y="b", title="T"),
            call("c4", "show_chart", unexpected=1),
            call("c5", "other_tool"),
        ),
        reply(text("I couldn't do that.")),
    ]
    answer = agent.ask("Delete everything")
    sent = results(gemini.requests[1])
    assert [step["call_id"] for step in sent] == ["c1", "c2", "c3", "c4", "c5"]
    assert all(step["is_error"] and output(step)["error"] for step in sent)
    assert "single SELECT" in answer.queries[0].error
    assert answer.charts == []


@pytest.mark.parametrize(
    ("sql", "chart", "message"),
    [
        ("SELECT * FROM range(9)", {"x": "range", "y": "range"}, "cut off"),
        (TOTALS_SQL, {"x": "region", "y": "nope"}, "Columns not found"),
        (TOTALS_SQL, {"x": "total", "y": "region"}, "must contain numbers"),
        ("SELECT region, amount FROM sales", {"x": "region", "y": "amount"}, "more than one row"),
    ],
)
def test_refuses_misleading_charts(agent, gemini, sql, chart, message):
    gemini.replies = [
        reply(call("c1", "run_sql", purpose="Data", sql=sql)),
        reply(call("c2", "show_chart", query_id="q1", chart_type="bar", title="T", **chart)),
        reply(text("Done.")),
    ]
    assert agent.ask("Chart it").charts == []
    assert message in output(results(gemini.requests[2])[-1])["error"]


def test_draws_dates_with_several_series(agent, gemini):
    sql = "SELECT day, coalesce(region, 'Unknown') AS region, amount FROM sales ORDER BY day"
    gemini.replies = [
        reply(call("c1", "run_sql", purpose="Trend", sql=sql)),
        reply(
            call(
                "c2", "show_chart", query_id="q1", chart_type="line",
                x="day", y="amount", series="region", title="Trend",
            )
        ),
        reply(text("Done.")),
    ]
    answer = agent.ask("Show the trend")
    spec = build_chart(answer.charts[0], answer.queries[0].result.data, "dark").to_dict()
    assert spec["encoding"]["x"]["type"] == "temporal"
    assert spec["encoding"]["color"]["scale"]["domain"] == ["North", "South", "Unknown"]


def test_stops_after_the_round_limit(agent, gemini):
    gemini.replies = [reply(call("c", "run_sql", purpose="Again", sql="SELECT 1 AS one"))]
    with pytest.raises(AgentError, match="too many steps"):
        agent.ask("Loop forever")
    assert len(gemini.requests) == MAX_ROUNDS
    choices = [request["generation_config"]["tool_choice"] for request in gemini.requests]
    assert choices == ["auto"] * (MAX_ROUNDS - 1) + ["none"]


def test_a_failed_question_is_not_kept(agent, gemini):
    gemini.replies = [(400, {"error": {"code": 400, "message": "Bad input"}})]
    with pytest.raises(AgentError, match="rejected the request"):
        agent.ask("First")
    gemini.replies = [reply(text("Hello."))]
    agent.ask("Second")
    assert len(gemini.requests[-1]["input"]) == 1


@pytest.mark.parametrize(
    ("status", "message", "expected"),
    [
        (400, "API key not valid.", "GEMINI_API_KEY"),
        (403, "Denied", "GEMINI_API_KEY"),
        (404, "Not found", "GEMINI_MODEL"),
    ],
)
def test_explains_api_errors(agent, gemini, status, message, expected):
    gemini.replies = [(status, {"error": {"code": status, "message": message}})]
    with pytest.raises(AgentError, match=expected):
        agent.ask("Hi")


def test_does_not_retry_usage_limits_and_shows_the_reason(agent, gemini):
    message = "Rate limit exceeded (limit: 20 requests per day on Free Tier)."
    gemini.replies = [(429, {"error": {"code": "too_many_requests", "message": message}})]
    with pytest.raises(AgentError) as caught:
        agent.ask("Hi")
    assert str(caught.value).endswith(f"Google's message: {message}")
    assert len(gemini.requests) == 1


def test_retries_once_when_the_model_is_busy(agent, gemini):
    busy = (503, {"error": {"code": "service_unavailable", "message": "High demand."}})
    gemini.replies = [busy, reply(text("Hello."))]
    assert agent.ask("Hi").text == "Hello."

    gemini.requests.clear()
    gemini.replies = [busy]
    with pytest.raises(AgentError, match="gemini-4-hydrogen is busy.*High demand"):
        agent.ask("Hi")
    assert len(gemini.requests) == 2


def test_reports_slow_replies(database, monkeypatch):
    monkeypatch.setattr(agent_module, "REQUEST_TIMEOUT_SECONDS", 0.2)
    with socket.create_server(("127.0.0.1", 0)) as server:  # Accepts calls but never replies.
        client = create_client("fake", f"http://127.0.0.1:{server.getsockname()[1]}")
        with pytest.raises(AgentError, match="took too long"):
            DataAgent(client, "gemini-4-hydrogen", database).ask("Hi")


def test_cut_off_answers_do_not_run_tools(agent, gemini):
    partial = call("c1", "run_sql", purpose="Partial", sql="SELECT 1 AS one")
    gemini.replies = [reply(text("Partly"), partial, status="incomplete")]
    try:
        answer = agent.ask("Long question")
    except AgentError:
        pass
    else:
        assert answer.incomplete and answer.queries == []
    assert len(gemini.requests) == 1


def test_reports_connection_failures(database):
    client = genai.Client(
        api_key="fake",
        http_options={"base_url": "http://127.0.0.1:1", "retry_options": {"attempts": 1}},
    )
    with pytest.raises(AgentError, match="Couldn't reach Gemini"):
        DataAgent(client, "gemini-4-hydrogen", database).ask("Hi")


def test_asks_once_to_check_numbers_that_are_not_in_the_results(agent, gemini):
    gemini.replies = [
        reply(call("c1", "run_sql", purpose="Totals", sql=TOTALS_SQL)),
        reply(text("North sold $31.00, which is 60% of sales.")),
        reply(text("North sold $30.50.")),
    ]
    answer = agent.ask("Which region sold the most?")
    assert answer.text == "North sold $30.50."
    assert answer.unverified == []
    check = gemini.requests[2]["input"][-1]
    assert check["type"] == "user_input"
    assert "$31.00, 60%" in check["content"][0]["text"]


def test_shows_numbers_that_still_do_not_match(agent, gemini):
    gemini.replies = [
        reply(call("c1", "run_sql", purpose="Totals", sql=TOTALS_SQL)),
        reply(text("North sold $31.00.")),
    ]
    answer = agent.ask("Which region sold the most?")
    assert answer.unverified == ["$31.00"]
    assert len(gemini.requests) == 3  # Only one check


def test_follow_ups_can_use_earlier_results(agent, gemini):
    gemini.replies = [
        reply(call("c1", "run_sql", purpose="Totals", sql=TOTALS_SQL)),
        reply(text("North sold $30.50.")),
    ]
    agent.ask("Which region sold the most?")
    gemini.replies = [reply(text("As before, North sold $30.50 in 2024."))]
    answer = agent.ask("Remind me?")
    assert answer.unverified == []
    assert len(gemini.requests) == 3
