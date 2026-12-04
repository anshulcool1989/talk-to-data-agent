import time

import pytest

from talk_to_data.database import DuckDBDatabase, QueryError


def test_schema_lists_tables_columns_and_row_counts(database):
    assert database.schema() == (
        "sales (4 rows): day DATE, region VARCHAR, amount DECIMAL(9,2)"
    )


def test_select_and_cte(database):
    result = database.query("WITH t AS (SELECT sum(amount) AS total FROM sales) FROM t")
    assert float(result.data["total"][0]) == 35.5
    assert not result.truncated


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE sales",
        "INSERT INTO sales VALUES (NULL, NULL, 1)",
        "SELECT 1; DROP TABLE sales",
        "COPY sales TO 'out.csv'",
        "ATTACH 'other.duckdb'",
        "SET enable_external_access = true",
        "INSTALL httpfs",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_text('/etc/passwd')",
        "SELECT * FROM '/etc/passwd.csv'",
        "SELECT * FROM missing_table",
        "not sql",
        "",
    ],
)
def test_refuses_unsafe_and_invalid_sql(database, sql):
    with pytest.raises(QueryError):
        database.query(sql)
    assert database.query("SELECT count(*) AS n FROM sales").data["n"][0] == 4


def test_row_limit(database):
    exact = database.query("SELECT * FROM range(5)")
    assert (len(exact.data), exact.truncated) == (5, False)
    over = database.query("SELECT * FROM range(6)")
    assert (len(over.data), over.truncated) == (5, True)


def test_stops_slow_queries_and_still_works_afterwards(db_path):
    database = DuckDBDatabase(db_path, timeout=0.5)
    started = time.monotonic()
    with pytest.raises(QueryError, match="took longer than"):
        database.query("SELECT sum(a.range * b.range) AS n FROM range(10000000) a, range(10000000) b")
    assert time.monotonic() - started < 10
    assert len(database.query("SELECT 1 AS one").data) == 1


def test_duplicate_column_names_are_refused(database):
    with pytest.raises(QueryError, match="unique name"):
        database.query("SELECT 1 AS a, 2 AS a")
