"""Streamlit chat for asking questions about the database."""

import streamlit as st
from google import genai

from talk_to_data.agent import AgentError, Answer, DataAgent, create_client
from talk_to_data.charts import build_chart
from talk_to_data.config import Settings, load_settings
from talk_to_data.database import DuckDBDatabase

EXAMPLES = [
    "How did revenue change each year, by channel?",
    "Which product categories sold the most in 2002?",
    "Which channel has the highest return rate?",
]


@st.cache_resource
def open_database(path: str, max_rows: int, timeout: float) -> DuckDBDatabase:
    return DuckDBDatabase(path, max_rows, timeout)


@st.cache_resource
def get_client(api_key: str) -> genai.Client:
    return create_client(api_key)


def new_agent(settings: Settings, database: DuckDBDatabase) -> DataAgent:
    notes = settings.notes_path.read_text() if settings.notes_path.is_file() else ""
    return DataAgent(get_client(settings.api_key), settings.model, database, notes)


def show_text(text: str) -> None:
    # Streamlit treats text between two dollar signs as a formula, so escape them.
    st.markdown(text.replace("\\$", "$").replace("$", "\\$"))


def show_answer(answer: Answer) -> None:
    show_text(answer.text)
    if answer.incomplete:
        st.warning("This answer was cut off, so it may be missing something.")
    if answer.unverified:
        st.warning(
            "These numbers don't match the query results, so check them: "
            + ", ".join(answer.unverified).replace("$", "\\$")
        )
    results = {run.id: run.result for run in answer.queries}
    for chart in answer.charts:
        st.altair_chart(
            build_chart(chart, results[chart.query_id].data, st.context.theme.type or "light"),
            width="stretch",
        )
    if answer.queries:
        with st.expander(f"Data and SQL used ({len(answer.queries)})"):
            for run in answer.queries:
                st.markdown("**Query**")
                st.text(run.purpose)
                st.code(run.sql, language="sql")
                if run.error:
                    st.caption("This query failed, so its results weren't used.")
                    st.text(run.error)
                else:
                    st.dataframe(run.result.data, hide_index=True)
                    if run.result.truncated:
                        st.caption(f"Only the first {len(run.result.data)} rows are shown.")
    else:
        st.caption("No query was run for this reply.")


st.set_page_config(page_title="Talk to your data", page_icon=":material/database:")
st.title("Talk to your data")

settings = load_settings()
try:
    database = open_database(
        str(settings.database_path), settings.max_rows, settings.query_timeout
    )
except Exception as error:
    st.error(f"Couldn't open the database: {error}")
    st.stop()

with st.sidebar:
    st.caption(f"Database: {settings.database_path.name}")
    st.caption(f"Model: {settings.model}")
    if st.button("New chat", width="stretch"):
        st.session_state.clear()
    st.caption(
        "Your questions, the database structure, data notes and query results are sent "
        "to the Gemini API. Check important numbers using the SQL shown with each answer."
    )

if not settings.api_key:
    st.info(
        "Add your Gemini API key to get started: copy `.env.example` to `.env`, set "
        "`GEMINI_API_KEY`, then refresh this page."
    )
    st.stop()

if "agent" not in st.session_state:
    st.session_state.agent = new_agent(settings, database)
    st.session_state.messages = []

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            show_text(message["content"])
        else:
            show_answer(message["content"])

question = st.chat_input("Ask a question about your data") or st.session_state.pop(
    "pending", None
)
if not st.session_state.messages and not question:
    with st.container(key="examples"):
        st.write("Try one of these:")
        for example in EXAMPLES:
            if st.button(example):
                st.session_state.pending = example
                st.rerun()
if question:
    with st.chat_message("user"):
        show_text(question)
    with st.chat_message("assistant"):
        answer = None
        with st.status("Working on it...", expanded=True) as status:
            st.caption("This takes several steps. If Gemini is busy, a step can take about 2 minutes.")
            try:
                answer = st.session_state.agent.ask(question, on_progress=st.text)
                status.update(label="Done", state="complete", expanded=False)
            except AgentError as error:
                status.update(label="Couldn't answer", state="error", expanded=False)
                failure = str(error)
        if answer:
            # Save the question and answer together, so a failure doesn't leave half.
            st.session_state.messages += [
                {"role": "user", "content": question},
                {"role": "assistant", "content": answer},
            ]
            show_answer(answer)
        else:
            st.error(failure)
