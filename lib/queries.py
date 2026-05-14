"""Reusable DuckDB queries returning pandas DataFrames.

Conventions:
  - Date filters are inclusive on both ends.
  - All queries operate against the `messages_priced` view (set up via
    `pricing.costed_messages_view`).
  - project_path is the cwd recorded in the transcript (truncated for display
    in the UI layer).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import duckdb
import pandas as pd


@dataclass
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    project: str | None = None  # exact match, None = all
    model: str | None = None    # exact match, None = all

    def where_sql(self, table_alias: str = "m") -> tuple[str, list]:
        clauses: list[str] = []
        params: list = []
        if self.date_from:
            clauses.append(f"{table_alias}.ts >= ?")
            params.append(self.date_from)
        if self.date_to:
            # inclusive end-of-day
            clauses.append(f"{table_alias}.ts < ?")
            params.append(self.date_to.fromordinal(self.date_to.toordinal() + 1))
        if self.project:
            clauses.append(f"{table_alias}.project_path = ?")
            params.append(self.project)
        if self.model:
            clauses.append(f"{table_alias}.model = ?")
            params.append(self.model)
        if not clauses:
            return "", params
        return "WHERE " + " AND ".join(clauses), params


def _df(conn: duckdb.DuckDBPyConnection, sql: str, params: list) -> pd.DataFrame:
    return conn.execute(sql, params).fetchdf()


# ---------- distinct dimension values for sidebar ----------

def distinct_projects(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT project_path FROM messages WHERE project_path IS NOT NULL ORDER BY 1"
    ).fetchall()]


def distinct_models(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT model FROM messages WHERE model IS NOT NULL ORDER BY 1"
    ).fetchall()]


def date_bounds(conn) -> tuple[date | None, date | None]:
    row = conn.execute(
        "SELECT MIN(ts)::DATE, MAX(ts)::DATE FROM messages"
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)


# ---------- KPIs ----------

def totals(conn, f: Filters) -> dict:
    where, params = f.where_sql("m")
    row = conn.execute(
        f"""
        SELECT
            COALESCE(SUM(cost_usd), 0)                                   AS cost_usd,
            COALESCE(SUM(input_tokens + output_tokens
                       + cache_read + cache_create_5m + cache_create_1h), 0) AS total_tokens,
            COALESCE(SUM(cache_read), 0)                                 AS cache_read,
            COALESCE(SUM(input_tokens + cache_read
                       + cache_create_5m + cache_create_1h), 0)          AS input_side_tokens,
            COUNT(*)                                                      AS message_count,
            COUNT(DISTINCT session_id)                                    AS session_count
        FROM messages_priced m
        {where}
        """,
        params,
    ).fetchone()
    keys = ["cost_usd", "total_tokens", "cache_read",
            "input_side_tokens", "message_count", "session_count"]
    return dict(zip(keys, row))


# ---------- time series ----------

def daily_cost_by_model(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT ts::DATE AS day, COALESCE(model, 'unknown') AS model,
               SUM(cost_usd) AS cost_usd,
               SUM(input_tokens + output_tokens
                 + cache_read + cache_create_5m + cache_create_1h) AS tokens
        FROM messages_priced m
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def daily_active_hours(conn, f: Filters, idle_gap_minutes: int = 5) -> pd.DataFrame:
    """Per day: wall-clock duration (session end - start) and active duration
    (sum of inter-message gaps ≤ idle_gap_minutes), aggregated session→day→all."""
    where, params = f.where_sql("m")
    gap_seconds = idle_gap_minutes * 60
    return _df(conn, f"""
        WITH ordered AS (
            SELECT m.session_id, m.ts,
                   LAG(m.ts) OVER (PARTITION BY m.session_id ORDER BY m.ts) AS prev_ts
            FROM messages m
            {where}
        ),
        per_session_day AS (
            SELECT session_id, ts::DATE AS day,
                   SUM(CASE WHEN prev_ts IS NULL THEN 0
                            WHEN EPOCH(ts) - EPOCH(prev_ts) > {gap_seconds} THEN 0
                            ELSE EPOCH(ts) - EPOCH(prev_ts)
                       END) AS active_sec,
                   EPOCH(MAX(ts)) - EPOCH(MIN(ts)) AS wall_sec
            FROM ordered
            GROUP BY 1, 2
        )
        SELECT day,
               SUM(active_sec) / 3600.0 AS active_hours,
               SUM(wall_sec)   / 3600.0 AS wall_hours
        FROM per_session_day
        GROUP BY 1
        ORDER BY 1
    """, params)


def hour_of_day_heatmap(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT
            EXTRACT(dow FROM ts)::INTEGER AS dow,
            EXTRACT(hour FROM ts)::INTEGER AS hour,
            COUNT(*) AS messages
        FROM messages m
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def session_timeline(conn, f: Filters, day: date) -> pd.DataFrame:
    where, params = f.where_sql("m")
    extra = ("AND " if where else "WHERE ") + "m.ts::DATE = ?"
    return _df(conn, f"""
        SELECT session_id, ANY_VALUE(project_path) AS project_path,
               MIN(ts) AS start_ts, MAX(ts) AS end_ts,
               COUNT(*) AS messages
        FROM messages m
        {where} {extra}
        GROUP BY 1
        ORDER BY 2
    """, params + [day])


def session_duration_histogram(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT session_id,
               (EPOCH(MAX(ts)) - EPOCH(MIN(ts))) / 60.0 AS duration_minutes
        FROM messages m
        {where}
        GROUP BY 1
        HAVING duration_minutes >= 0
    """, params)


# ---------- by project / model ----------

def by_project(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT project_path,
               SUM(cost_usd) AS cost_usd,
               SUM(input_tokens + output_tokens
                 + cache_read + cache_create_5m + cache_create_1h) AS tokens,
               COUNT(*) AS messages,
               COUNT(DISTINCT session_id) AS sessions
        FROM messages_priced m
        {where}
        GROUP BY 1
        ORDER BY cost_usd DESC NULLS LAST
    """, params)


def daily_cost_by_project(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT ts::DATE AS day, project_path, SUM(cost_usd) AS cost_usd
        FROM messages_priced m
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def by_model(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT COALESCE(model, 'unknown') AS model,
               SUM(input_tokens)    AS input_tokens,
               SUM(output_tokens)   AS output_tokens,
               SUM(cache_read)      AS cache_read,
               SUM(cache_create_5m) AS cache_create_5m,
               SUM(cache_create_1h) AS cache_create_1h,
               SUM(cost_usd)        AS cost_usd,
               COUNT(*)             AS messages
        FROM messages_priced m
        {where}
        GROUP BY 1
        ORDER BY cost_usd DESC NULLS LAST
    """, params)


# ---------- tool actions ----------

def tool_calls_by_day(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("t")
    return _df(conn, f"""
        SELECT ts::DATE AS day, tool_name,
               COUNT(*) AS calls,
               SUM(CASE WHEN rejected THEN 1 ELSE 0 END) AS rejected
        FROM tool_uses t
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def permission_mode_breakdown(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("t")
    return _df(conn, f"""
        SELECT COALESCE(permission_mode, 'unknown') AS permission_mode,
               COUNT(*) AS calls
        FROM tool_uses t
        {where}
        GROUP BY 1
        ORDER BY calls DESC
    """, params)


# ---------- sessions ----------

def sessions_table(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        WITH agg AS (
            SELECT session_id, ANY_VALUE(project_path) AS project_path,
                   ANY_VALUE(entrypoint) AS entrypoint,
                   MIN(ts) AS start_ts, MAX(ts) AS end_ts,
                   COUNT(*) AS messages,
                   SUM(input_tokens + output_tokens
                     + cache_read + cache_create_5m + cache_create_1h) AS tokens,
                   SUM(cost_usd) AS cost_usd
            FROM messages_priced m
            {where}
            GROUP BY 1
        ),
        tools AS (
            SELECT session_id, COUNT(*) AS tool_calls,
                   SUM(CASE WHEN rejected THEN 1 ELSE 0 END) AS rejected
            FROM tool_uses
            GROUP BY 1
        )
        SELECT a.*, COALESCE(t.tool_calls, 0) AS tool_calls,
               COALESCE(t.rejected, 0) AS rejected,
               (EPOCH(a.end_ts) - EPOCH(a.start_ts)) / 60.0 AS duration_minutes
        FROM agg a
        LEFT JOIN tools t USING (session_id)
        ORDER BY a.start_ts DESC
    """, params)
