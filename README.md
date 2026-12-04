# Talk to your data

A chat app that answers plain-English questions about a SQL database. It gives you the
numbers, useful insights and a chart when one helps. You can also see the SQL and data
behind each answer.

It uses Gemini, Streamlit and DuckDB, with the TPC-DS retail sample (store, catalog and
web sales, returns, customers and inventory, 1998–2003).

![The app answering questions about 2021 and 2001 sales, returns and inventory](docs/screenshot.png)

## How accurate is it?

36 test questions, each checked by a person against the database. A wrong number
anywhere in an answer, insights included, counts as a fail.

| Version | Score |
|---|---|
| First version | 29/36 (81%) |
| + Data dictionary, full column names, a rule that insights must come from queries | 32/36 (89%) |
| + The app checks every number in the answer against the query results | 34/36 (94%) |
| + Notes on duplicate customer names and missing promotions | **35/36 (97%)** |

All with `gemini-3.1-flash-lite` on the free tier. Each test ran once per version, so a
difference of one test can be chance. Details are in [evals/README.md](evals/README.md).

What made the difference:

- **Data notes** ([knowledge/tpcds.md](knowledge/tpcds.md)): what each row means, every
  join, metric definitions and known data problems, such as quarter columns that put
  April 1 in the wrong quarter.
- **A number check**: numbers Gemini works out in its head are often wrong, so the app
  sends back any answer with a number that isn't in the query results.

## Get started

You need [uv](https://docs.astral.sh/uv/) and a
[Gemini API key](https://aistudio.google.com/apikey).

1. Install the packages: `uv sync`
2. Create the sample database (about 36 MB):

   ```bash
   uv run python -c "import duckdb; c = duckdb.connect('data/tpcds.duckdb'); c.execute('INSTALL tpcds'); c.execute('LOAD tpcds'); c.execute('CALL dsdgen(sf=0.1)')"
   ```

3. Create your settings file: `cp .env.example .env`
4. Open `.env` and set `GEMINI_API_KEY`.
5. Start the app: `uv run streamlit run app.py`

Then open http://localhost:8501. To run the tests (no API key needed), use `uv run pytest`.

## If it's slow or doesn't answer

- **Usage limit:** Gemini's free tier has a daily request limit for each model. Each
  question usually takes three or more requests, so you can reach it quickly. The app
  shows Google's message, which can include your limit and when to try again.
- **Model busy or too slow:** try again later, or change `GEMINI_MODEL` in `.env`.
  Restart the app after changing `.env`.
- **Page doesn't load:** use **Ctrl+C** to stop the app. Ctrl+Z only pauses it, so it
  keeps its port but can't respond. Enter `fg` in the same terminal to resume it, then
  press Ctrl+C. Repeat for each paused copy (`jobs` lists them).

## How it works

1. Gemini gets your question, recent chat history, the database structure and the data notes.
2. It writes SQL. The app runs the query and sends the results back to Gemini. Gemini can
   run more queries to fix errors or check results.
3. Gemini writes the answer. Charts are drawn directly from query results, not from
   numbers Gemini types.
4. The app checks each number in the answer against the query results, the question and
   the data notes, allowing for rounding. If any don't match, it asks Gemini once to
   check them with a query or correct them. Numbers that still don't match are shown
   with a warning. This catches totals, shares and averages worked out without a query,
   but not wrong words such as "highest" or "grew", or a right number given the wrong label.

| File | What it does |
|---|---|
| `app.py` | Chat screen |
| `talk_to_data/agent.py` | Gemini instructions, tools and question-answering steps |
| `talk_to_data/database.py` | Read-only database access |
| `talk_to_data/charts.py` | Charts |
| `talk_to_data/numbers.py` | Checks that numbers in answers match the query results |
| `talk_to_data/config.py` | Settings |
| `knowledge/tpcds.md` | Data notes and data dictionary: what each row means, every join, metric definitions, column values and known data problems |
| `evals/` | Accuracy tests. See [evals/README.md](evals/README.md) |

**Keep the data notes accurate.** They have a big effect on whether answers are right.
If an answer uses the wrong definition, correct it there. Start a new chat to use the
updated notes.

## Safety and privacy

- The database is opened read-only, and only single `SELECT` statements are allowed. SQL
  can't access other files or the internet. Queries have row, time and memory limits.
- Your questions, the database structure, data notes and query results are sent to the
  Gemini API. Results can include personal data if a question needs it. The app turns off
  stored interactions (`store=False`), but Google's API terms still apply, and may differ
  between free and paid use. Check them before using real data, and leave out any
  sensitive tables or columns.
- The app has no login, so it only accepts connections from your computer. Add a login
  before you share it.
- Gemini can make mistakes, such as writing SQL that runs but answers the wrong question.
  Check the SQL before relying on important numbers.

## Use another database

- **Another DuckDB file:** set `DATABASE_PATH` in `.env`. Write notes for the new data and
  set `DATA_NOTES_PATH` to that file. Also update the example questions in `app.py`.
- **Postgres, MySQL, Snowflake and others:** add a class to `database.py` with the same
  `dialect`, `schema()` and `query()` as `DuckDBDatabase`, then use it in `app.py`. It
  needs its own row and time limits. Connect with a database user that can only read the
  tables you want to make available.
