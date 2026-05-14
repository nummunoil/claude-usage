"""DuckDB schema + connection."""
from __future__ import annotations

import duckdb
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    uuid               TEXT PRIMARY KEY,
    ts                 TIMESTAMP,
    session_id         TEXT,
    project_path       TEXT,
    model              TEXT,
    input_tokens       INTEGER,
    output_tokens      INTEGER,
    cache_read         INTEGER,
    cache_create_5m    INTEGER,
    cache_create_1h    INTEGER,
    service_tier       TEXT,
    entrypoint         TEXT,
    version            TEXT,
    git_branch         TEXT,
    has_tool_use       BOOLEAN,
    has_thinking       BOOLEAN
);

CREATE TABLE IF NOT EXISTS tool_uses (
    tool_use_id        TEXT PRIMARY KEY,
    ts                 TIMESTAMP,
    session_id         TEXT,
    project_path       TEXT,
    message_uuid       TEXT,
    tool_name          TEXT,
    rejected           BOOLEAN DEFAULT FALSE,
    permission_mode    TEXT
);

CREATE TABLE IF NOT EXISTS turn_durations (
    uuid               TEXT PRIMARY KEY,
    ts                 TIMESTAMP,
    session_id         TEXT,
    project_path       TEXT,
    duration_ms        INTEGER
);

CREATE TABLE IF NOT EXISTS files (
    file_path          TEXT PRIMARY KEY,
    session_id         TEXT,
    mtime              DOUBLE,
    size_bytes         BIGINT,
    last_parsed_at     TIMESTAMP,
    message_count      INTEGER
);

CREATE TABLE IF NOT EXISTS prices (
    model                       TEXT PRIMARY KEY,
    input_per_mtok              DOUBLE,
    output_per_mtok             DOUBLE,
    cache_read_per_mtok         DOUBLE,
    cache_create_5m_per_mtok    DOUBLE,
    cache_create_1h_per_mtok    DOUBLE
);
"""


def connect(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(db_path))
    conn.execute(SCHEMA)
    return conn


def reset_prices(conn: duckdb.DuckDBPyConnection, rows: list[dict]) -> None:
    conn.execute("DELETE FROM prices")
    if not rows:
        return
    conn.executemany(
        """INSERT INTO prices VALUES (?,?,?,?,?,?)""",
        [
            (
                r["model"],
                r["input_per_mtok"],
                r["output_per_mtok"],
                r["cache_read_per_mtok"],
                r["cache_create_5m_per_mtok"],
                r["cache_create_1h_per_mtok"],
            )
            for r in rows
        ],
    )
