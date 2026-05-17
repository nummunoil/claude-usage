from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import duckdb
import pandas as pd


def _detect_local_tz() -> str | None:
    try:
        link = os.readlink("/etc/localtime")
    except OSError:
        return None
    marker = "zoneinfo/"
    i = link.find(marker)
    return link[i + len(marker):] if i >= 0 else None


# UTC→local via AT TIME ZONE (DST-safe); fixed-offset fallback if IANA undetected.
_LOCAL_TZ = _detect_local_tz()
if _LOCAL_TZ:
    _LTS_TEMPLATE = f"({{col}} AT TIME ZONE 'UTC' AT TIME ZONE '{_LOCAL_TZ}')"
else:
    _offset_s = int(datetime.now(timezone.utc).astimezone().utcoffset().total_seconds())
    _LTS_TEMPLATE = f"({{col}} + INTERVAL '{_offset_s} seconds')"


def lts(col: str = "ts") -> str:
    return _LTS_TEMPLATE.format(col=col)


@dataclass
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    project: str | None = None
    model: str | None = None

    def where_sql(self, table_alias: str = "m", has_model: bool = True) -> tuple[str, list]:
        clauses: list[str] = []
        params: list = []
        local_ts = lts(f"{table_alias}.ts")
        if self.date_from:
            clauses.append(f"{local_ts} >= ?")
            params.append(self.date_from)
        if self.date_to:
            clauses.append(f"{local_ts} < ?")
            params.append(self.date_to + timedelta(days=1))
        if self.project:
            clauses.append(f"{table_alias}.project_path = ?")
            params.append(self.project)
        if self.model and has_model:
            clauses.append(f"{table_alias}.model = ?")
            params.append(self.model)
        if not clauses:
            return "", params
        return "WHERE " + " AND ".join(clauses), params


def _df(conn: duckdb.DuckDBPyConnection, sql: str, params: list) -> pd.DataFrame:
    return conn.execute(sql, params).fetchdf()



def distinct_projects(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT project_path FROM messages WHERE project_path IS NOT NULL ORDER BY 1"
    ).fetchall()]


def distinct_models(conn) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT model FROM messages WHERE model IS NOT NULL AND model <> '<synthetic>' ORDER BY 1"
    ).fetchall()]


def date_bounds(conn) -> tuple[date | None, date | None]:
    row = conn.execute(
        f"SELECT MIN({lts()})::DATE, MAX({lts()})::DATE FROM messages"
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)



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



def daily_cost_by_model(conn, f: Filters) -> pd.DataFrame:
    where, params = f.where_sql("m")
    return _df(conn, f"""
        SELECT {lts('m.ts')}::DATE AS day, COALESCE(model, 'unknown') AS model,
               SUM(cost_usd) AS cost_usd,
               SUM(input_tokens + output_tokens
                 + cache_read + cache_create_5m + cache_create_1h) AS tokens
        FROM messages_priced m
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def daily_active_hours(conn, f: Filters, idle_gap_minutes: int = 5) -> pd.DataFrame:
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
            SELECT session_id, {lts()}::DATE AS day,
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
            EXTRACT(dow FROM {lts('m.ts')})::INTEGER AS dow,
            EXTRACT(hour FROM {lts('m.ts')})::INTEGER AS hour,
            COUNT(*) AS messages
        FROM messages m
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def session_timeline(conn, f: Filters, day: date) -> pd.DataFrame:
    where, params = f.where_sql("m")
    extra = ("AND " if where else "WHERE ") + f"{lts('m.ts')}::DATE = ?"
    return _df(conn, f"""
        SELECT session_id, ANY_VALUE(project_path) AS project_path,
               MIN({lts()}) AS start_ts, MAX({lts()}) AS end_ts,
               COUNT(*) AS messages
        FROM messages m
        {where} {extra}
        GROUP BY 1
        ORDER BY start_ts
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
        SELECT {lts('m.ts')}::DATE AS day, project_path, SUM(cost_usd) AS cost_usd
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



def _tool_uses_from(f: Filters) -> tuple[str, str, list]:
    # tool_uses has no model column — JOIN messages when filtering by model.
    where, params = f.where_sql("t", has_model=False)
    if f.model:
        from_clause = "tool_uses t JOIN messages m ON m.uuid = t.message_uuid"
        extra = "m.model = ?"
        where = (where + " AND " if where else "WHERE ") + extra
        params = params + [f.model]
    else:
        from_clause = "tool_uses t"
    return from_clause, where, params


def tool_calls_by_day(conn, f: Filters) -> pd.DataFrame:
    from_clause, where, params = _tool_uses_from(f)
    return _df(conn, f"""
        SELECT {lts('t.ts')}::DATE AS day, t.tool_name,
               COUNT(*) AS calls,
               SUM(CASE WHEN t.rejected THEN 1 ELSE 0 END) AS rejected
        FROM {from_clause}
        {where}
        GROUP BY 1, 2
        ORDER BY 1, 2
    """, params)


def approvals_by_day(conn, f: Filters) -> pd.DataFrame:
    from_clause, where, params = _tool_uses_from(f)
    return _df(conn, f"""
        SELECT {lts('t.ts')}::DATE AS day,
               SUM(CASE WHEN COALESCE(t.permission_mode, 'default') = 'default' AND NOT t.rejected THEN 1 ELSE 0 END) AS estimated_approvals,
               SUM(CASE WHEN COALESCE(t.permission_mode, 'default') != 'default' AND NOT t.rejected THEN 1 ELSE 0 END) AS auto_approved,
               SUM(CASE WHEN t.rejected THEN 1 ELSE 0 END) AS rejected
        FROM {from_clause}
        {where}
        GROUP BY 1
        ORDER BY 1
    """, params)


def permission_mode_breakdown(conn, f: Filters) -> pd.DataFrame:
    from_clause, where, params = _tool_uses_from(f)
    return _df(conn, f"""
        SELECT COALESCE(t.permission_mode, 'default') AS permission_mode,
               COUNT(*) AS calls
        FROM {from_clause}
        {where}
        GROUP BY 1
        ORDER BY calls DESC
    """, params)



def turn_durations(conn, f: Filters) -> pd.DataFrame:
    # turn_durations has no `model` column — model filter is ignored.
    where, params = f.where_sql("t", has_model=False)
    return _df(conn, f"""
        SELECT t.duration_ms / 1000.0 AS duration_sec
        FROM turn_durations t
        {where}
    """, params)


def sessions_table(conn, f: Filters) -> pd.DataFrame:
    where_m, params_m = f.where_sql("m")
    from_t, where_t, params_t = _tool_uses_from(f)
    return _df(conn, f"""
        WITH agg AS (
            SELECT session_id, ANY_VALUE(project_path) AS project_path,
                   ANY_VALUE(entrypoint) AS entrypoint,
                   MIN({lts()}) AS start_ts, MAX({lts()}) AS end_ts,
                   COUNT(*) AS messages,
                   SUM(input_tokens + output_tokens
                     + cache_read + cache_create_5m + cache_create_1h) AS tokens,
                   SUM(cost_usd) AS cost_usd
            FROM messages_priced m
            {where_m}
            GROUP BY 1
        ),
        tools AS (
            SELECT t.session_id, COUNT(*) AS tool_calls,
                   SUM(CASE WHEN t.rejected THEN 1 ELSE 0 END) AS rejected
            FROM {from_t}
            {where_t}
            GROUP BY 1
        )
        SELECT a.*, COALESCE(t.tool_calls, 0) AS tool_calls,
               COALESCE(t.rejected, 0) AS rejected,
               (EPOCH(a.end_ts) - EPOCH(a.start_ts)) / 60.0 AS duration_minutes
        FROM agg a
        LEFT JOIN tools t USING (session_id)
        ORDER BY a.start_ts DESC
    """, params_m + params_t)
