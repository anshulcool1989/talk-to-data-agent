"""Read-only database access.

The agent only uses the `Database` interface. To support another SQL database,
write a class with the same members and use it in app.py. Always connect with a
database user that only has read access: that, not SQL checking, is the real
protection.
"""

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import duckdb
import pandas as pd


class QueryError(Exception):
    """A query was refused or failed. The message is safe to show the model."""


@dataclass(frozen=True)
class QueryResult:
    sql: str
    data: pd.DataFrame
    truncated: bool  # True if the query had more rows than the limit


class Database(Protocol):
    dialect: str

    def schema(self) -> str: ...

    def query(self, sql: str) -> QueryResult: ...


class DuckDBDatabase:
    dialect = "DuckDB"

    def __init__(self, path: Path, max_rows: int = 200, timeout: float = 30):
        if not Path(path).is_file():
            raise FileNotFoundError(f"Database file not found: {path}")
        self.max_rows = max_rows
        self.timeout = timeout
        # Read-only blocks changes to the data. Turning off external access stops
        # SQL from reading or writing other files or URLs, and locking the
        # configuration stops SQL from turning it back on.
        self._connection = duckdb.connect(
            str(path),
            read_only=True,
            config={
                "enable_external_access": "false",
                "memory_limit": "2GB",
                "lock_configuration": "true",
            },
        )

    def schema(self) -> str:
        """Every table with its row count, columns and types, as text."""
        with self._connection.cursor() as cursor:
            columns = cursor.execute(
                """
                SELECT table_schema, table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema NOT IN ('information_schema', 'pg_catalog')
                ORDER BY table_schema, table_name, ordinal_position
                """
            ).fetchall()
            tables: dict[tuple[str, str], list[str]] = {}
            for schema, table, column, data_type in columns:
                tables.setdefault((schema, table), []).append(f"{column} {data_type}")

            lines = []
            for (schema, table), definitions in tables.items():
                source = ".".join(
                    '"' + name.replace('"', '""') + '"' for name in (schema, table)
                )
                rows = cursor.execute(f"SELECT count(*) FROM {source}").fetchone()[0]
                name = table if schema == "main" else f"{schema}.{table}"
                lines.append(f"{name} ({rows:,} rows): {', '.join(definitions)}")
        return "\n".join(lines)

    def query(self, sql: str) -> QueryResult:
        """Run one SELECT statement, with row and time limits."""
        try:
            statements = duckdb.extract_statements(sql)
        except duckdb.Error as error:
            raise QueryError(str(error)) from error
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise QueryError("Only a single SELECT statement is allowed.")

        with self._connection.cursor() as cursor:
            timed_out = threading.Event()

            def stop() -> None:
                timed_out.set()
                cursor.interrupt()

            timer = threading.Timer(self.timeout, stop)
            timer.start()
            try:
                cursor.execute(sql)
                names = [column[0] for column in cursor.description]
                # One extra row shows whether the result was cut off.
                rows = cursor.fetchmany(self.max_rows + 1)
            except duckdb.Error as error:
                if timed_out.is_set():
                    raise QueryError(
                        f"The query took longer than {self.timeout:g} seconds and was "
                        "stopped. Aggregate or filter the data sooner."
                    ) from error
                raise QueryError(str(error)) from error
            finally:
                timer.cancel()
                timer.join()

        if len(set(names)) != len(names):
            raise QueryError("Give every result column a unique name using AS.")
        return QueryResult(
            sql=sql,
            data=pd.DataFrame(rows[: self.max_rows], columns=names),
            truncated=len(rows) > self.max_rows,
        )
