import duckdb
import pytest

from talk_to_data.database import DuckDBDatabase


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.duckdb"
    with duckdb.connect(str(path)) as connection:
        connection.execute(
            """
            CREATE TABLE sales (day DATE, region VARCHAR, amount DECIMAL(9, 2));
            INSERT INTO sales VALUES
                ('2024-01-01', 'North', 10.50), ('2024-01-01', 'South', 5),
                ('2024-01-02', 'North', 20), ('2024-01-02', NULL, NULL);
            """
        )
    return path


@pytest.fixture
def database(db_path):
    return DuckDBDatabase(db_path, max_rows=5, timeout=10)
