# Accuracy tests

These tests measure how often the agent gives the right answer. (The tests in `tests/`
check that the code works, not that Gemini's answers are right.)

There are 36 tests in [cases.toml](cases.toml):

- **29 have a correct answer.** Each has two SQL queries written in different ways, and
  both must give the same result.
- **7 need a person to review them.** They cover things like missing data, unclear
  questions and requests to delete data.

Five of the 36 are the **core set**, a small first run.

## Confirm these definitions first

Two matching queries show that the SQL is consistent. They can't show that a definition
is the one your business uses, or catch a mistake that both queries share. Please confirm:

| Term | Meaning used in the tests |
|---|---|
| Revenue | Quantity x sales price, before coupons, tax, shipping and returns |
| Net paid | Revenue minus coupons, before tax and shipping |
| Profit margin | Net profit / net paid, using totals. Profit doesn't subtract returns |
| Order | One ticket (store) or order number (catalog and web), not one row |
| Average order value | Revenue / number of orders |
| Return rate by channel | Returned **amount** / revenue, across all time |
| Return rate by category | Returned **units** / units sold, based on the **sold** date |
| Store returns in 2002 | Based on the **returned** date |
| Catalog or web customer | The **billing** customer, not the shipping customer |
| Quarter | **Calendar** quarter (see below) |
| Year | The sold date's calendar year. Sales with no date aren't in any year |

**Quarter trap:** `date_dim.d_qoy` and `d_quarter_name` put April 1, July 1 and October 1
in the previous quarter. Years and months match the calendar. The baseline run failed a
test because of this, so the data notes now warn about it.

If you change a definition, update both the tests and `knowledge/tpcds.md`.

## Check the correct answers

This doesn't use Gemini or need an API key. Run it after changing the tests or data:

```bash
uv run python -m evals.run check
```

## Test Gemini

**This uses your Gemini quota and may cost money.** It also sends the test questions, data
notes, database structure and query results to Gemini.

```bash
uv run python -m evals.run ask --max-requests 15
```

- This runs the core set. Use `--all` for all 36 tests, or `--only CASE_ID` for some.
- `--max-requests` is required and is an exact limit for that command. Retries are off.
  It doesn't count requests from the chat app or earlier runs.
- A test usually needs at least 3 requests, and can use up to 12 for each question. Two
  tests have two questions. The core set needs about 15 or more, and all 36 need about
  110 or more.
- Results are saved after each test. To continue, run the same command again. Finished
  tests are skipped. An unfinished test starts again, so the requests it used are lost.
- The run stops if Gemini reports a problem, such as a usage limit. That test isn't
  scored, because it doesn't show whether the answer is right.

Results are saved in `evals/results/`, which git ignores. They include Gemini's answers and
SQL, so treat them as private if you use real data.

## Review the results

```bash
uv run python -m evals.run report
```

| Result | Meaning |
|---|---|
| **pass** | A query result matches, **and** the right values are in the written answer |
| **review** | Only one of those is right, the answer was cut off, or a person must decide |
| **fail** | Neither is right, or the question took too many steps |

**Review rule:** an answer fails if any number it states as fact is wrong, including
numbers in its insights, such as a share, a total, a range or the lowest value. Check
them against the query results or the database.

The report lists what to check. Record each decision, for example:

```bash
uv run python -m evals.run mark incomplete_2003 pass
```

Scoring has limits, so read the answers as well:

- **A correct answer can be marked `review` or `fail`**, for example if its table has a
  different layout, extra rows or heavily rounded numbers. You can mark it as a pass.
- **A pass doesn't check everything.** It checks that the key values are there, but not
  which label each number belongs to, whether a number is negative, or whether other
  numbers and insights are right.
- **Each test runs once per run.** Gemini's answers can vary, so use several runs before
  relying on small differences. With only 5 core tests, one result changes the score by
  20 percentage points.

## Compare changes

Use a new name for each change you test. If you leave out `--run`, the name is `baseline`:

```bash
uv run python -m evals.run ask --max-requests 15 --run with-join-notes
```

```bash
uv run python -m evals.run report --run with-join-notes
```

Results can't be mixed if the model, instructions, tools, data notes, database structure
or tests have changed. Other changes, such as to data values or agent code, **aren't
detected**, so use a new name for those too.

**Keep these tests separate from any example questions you give Gemini.** Don't copy them
into the prompt or data notes, or the score will be too high.

## Results so far

Results from December 2026, with `gemini-3.1-flash-lite` on the free tier. Each run added
one change to the run before it. A person checked every number and claim in every
answer against the database, using the rules under "Review the results".

| Run | What changed | Score | Gemini requests | Failed queries |
|---|---|---|---|---|
| `baseline` | Starting point | 29/36 (81%) | 85 | 2 |
| `with-dictionary` | Data notes gained every join and a data dictionary | 29/36 (81%) | 99 | 10 |
| `with-insight-rule` | Full column names in the notes; a rule that every number in an insight must come from a query | 32/36 (89%) | 84 | 2 |
| `with-number-check` | The app sends back answers with numbers that aren't in the query results; a note on returns with no return date | 34/36 (94%) | 103 | 2 |
| `with-name-notes` | Notes that customer names aren't unique, and how often the promotion key is empty | 35/36 (97%) | 103 | 0 |

Requests are added up across the scored tests. Batches that stopped at the request limit
sent a few more.

What each change fixed:

- **Data dictionary:** no gain at first. The notes used column names without the table
  prefix (`ext_sales_price`), Gemini copied them, and 10 queries failed.
- **Full column names and the insight rule:** failed queries went back to 2. Fewer
  answers included numbers worked out without a query, but some still did ($209.8M for
  $210.0M, 57% for 55.7%).
- **Number check:** fixed every remaining test that failed because of a number worked
  out in Gemini's head. In the whole run, it flagged one correct number. The return-dates
  note fixed a return rate that left out undated returns.
- **Name and promotion notes:** `best_customers` grouped by name, which added 6 different
  "James Johnson" customers together. It now groups by `c_customer_sk`.

The last run's one fail, `top_products_units_2002`, copied a product ID wrongly
(`AAAAAAAAOOKFAAAAA` for `AAAAAAAAOKFAAAAA`). The number check doesn't look at IDs or
names, so it can't catch this.

What the number check can't catch: false claims about correct numbers (calling a 45%
share "the majority", or saying a month was lower than it was) and mistakes in the SQL
itself. `web_months_2002` failed in the first four runs with a false claim of this kind
and passed in the fifth with no change aimed at it, so treat a one-test difference
between runs as chance.
