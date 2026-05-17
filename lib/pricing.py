from __future__ import annotations

import csv
from pathlib import Path

import duckdb


def load_prices_csv(csv_path: Path) -> list[dict]:
    rows: list[dict] = []
    with csv_path.open(encoding="utf-8") as fh:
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
    # Excludes `<synthetic>` (cancel/interrupt placeholders, zero tokens).
    conn.execute(
        f"""
        CREATE OR REPLACE VIEW messages_priced AS
        SELECT
            m.*,
            ({COST_EXPR}) AS cost_usd,
            (p.model IS NULL) AS unpriced
        FROM messages m
        LEFT JOIN prices p ON p.model = m.model
        WHERE COALESCE(m.model, '') <> '<synthetic>'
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
            WHERE p.model IS NULL
              AND m.model IS NOT NULL
              AND m.model <> '<synthetic>'
            """
        ).fetchall()
    ]
