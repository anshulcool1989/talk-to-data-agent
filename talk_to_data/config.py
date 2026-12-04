"""Settings, read from environment variables or a .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    api_key: str | None
    model: str
    database_path: Path
    notes_path: Path
    max_rows: int
    query_timeout: float


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")

    def env(name: str, default: str) -> str:
        return os.getenv(name) or default

    return Settings(
        api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or None,
        model=env("GEMINI_MODEL", "gemini-4-hydrogen"),
        # Absolute paths are kept as they are; relative ones start at the project root.
        database_path=ROOT / env("DATABASE_PATH", "data/tpcds.duckdb"),
        notes_path=ROOT / env("DATA_NOTES_PATH", "knowledge/tpcds.md"),
        max_rows=int(env("MAX_ROWS", "200")),
        query_timeout=float(env("QUERY_TIMEOUT_SECONDS", "30")),
    )
