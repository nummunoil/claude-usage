"""Pricing layer: load CSV into DuckDB, expose cost SQL fragments.

Prices are USD per 1M tokens. Update prices.csv when Anthropic changes pricing.
Unknown models fall back to claude-opus-4-7 row (best-effort) and are reported in
the UI as "unpriced models" so the user can add them.
"""
from __future__ import annotations

import csv
from pathlib import Path

import duckdb


def load_prices_csv(csv_path: Path) -> list[dict]:
    rows: list[dict] = []
    with csv_path.open() as fh:
        reader = csv.DictReader(fh)
        for r in reader:
            rows.append(
                {
                    "model": r["model"].strip(),
                    "input_per_mtok": float(r["input_per_mtok"]),
                    "output_per_mtok": float(r["output_per_mtok"]),
                    "cache_read_per_mtok": float(r["cache_read_per_mtok"]),
                    "cache_create_5m_per_mtok": float(r["cache_create_5m_per_mtok"]),
                    "cache_create_1h_per_mtok": float(r["cache_create_1h_per_mtok"]),
                }
            )
    return rows


# SQL fragment computing cost in USD for a row of `messages` joined with `prices`.
# Use as: SELECT m.*, {COST_EXPR} AS cost_usd FROM messages m LEFT JOIN prices p ...
COST_EXPR = """
COALESCE(
    (m.input_tokens     * p.input_per_mtok            ) / 1e6
  + (m.output_tokens    * p.output_per_mtok           ) / 1e6
  + (m.cache_read       * p.cache_read_per_mtok       ) / 1e6
  + (m.cache_create_5m  * p.cache_create_5m_per_mtok  ) / 1e6
  + (m.cache_create_1h  * p.cache_create_1h_per_mtok  ) / 1e6
, 0)
"""


def costed_messages_view(conn: duckdb.DuckDBPyConnection) -> None:
    """Create/replace a view `messages_priced` joining messages × prices with cost."""
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW messages_priced AS
        SELECT
            m.*,
            ({COST_EXPR}) AS cost_usd,
            (p.model IS NULL) AS unpriced
        FROM messages m
        LEFT JOIN prices p ON p.model = m.model
        """
    )


def unpriced_models(conn: duckdb.DuckDBPyConnection) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            """
            SELECT DISTINCT m.model
            FROM messages m
            LEFT JOIN prices p ON p.model = m.model
            WHERE p.model IS NULL AND m.model IS NOT NULL
            """
        ).fetchall()
    ]
