"""Streamlit dashboard for personal Claude Code usage.

Run:
    streamlit run app.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib.db import connect, reset_prices
from lib.pricing import costed_messages_view, load_prices_csv, unpriced_models
from lib.queries import (
    Filters,
    by_model,
    by_project,
    daily_active_hours,
    daily_cost_by_model,
    daily_cost_by_project,
    date_bounds,
    distinct_models,
    distinct_projects,
    hour_of_day_heatmap,
    permission_mode_breakdown,
    session_duration_histogram,
    session_timeline,
    sessions_table,
    tool_calls_by_day,
    totals,
)

PROJECT_ROOT = Path(__file__).parent
DB_PATH = PROJECT_ROOT / "data" / "usage.duckdb"
PRICES_CSV = PROJECT_ROOT / "prices.csv"

st.set_page_config(page_title="Claude Code usage", layout="wide", page_icon="📊")


# ---------- connection & price refresh (cached per session) ----------

@st.cache_resource
def get_conn() -> duckdb.DuckDBPyConnection:
    conn = connect(DB_PATH)
    return conn


def refresh_view(conn: duckdb.DuckDBPyConnection) -> None:
    """Re-load prices.csv and rebuild the priced view. Cheap; safe to call often."""
    rows = load_prices_csv(PRICES_CSV)
    reset_prices(conn, rows)
    costed_messages_view(conn)


def project_label(path: str | None, max_len: int = 32) -> str:
    if not path:
        return "(unknown)"
    name = Path(path).name or path
    return name if len(name) <= max_len else "…" + name[-(max_len - 1):]


def fmt_usd(x: float) -> str:
    return f"${x:,.2f}"


def fmt_int(x: int | float) -> str:
    return f"{int(x):,}"


def fmt_hours(seconds_or_hours: float, is_hours: bool = True) -> str:
    h = seconds_or_hours if is_hours else seconds_or_hours / 3600
    if h >= 1:
        return f"{h:,.1f} h"
    return f"{h*60:,.0f} m"


# ---------- sidebar ----------

def render_sidebar(conn) -> tuple[Filters, dict]:
    st.sidebar.title("Claude Code usage")

    # ----- refresh button (phase 8) -----
    sync_msg_slot = st.sidebar.empty()
    if st.sidebar.button("↻ Refresh data", width="stretch"):
        with st.spinner("Parsing transcripts…"):
            result = subprocess.run(
                [sys.executable, str(PROJECT_ROOT / "parse.py")],
                capture_output=True,
                text=True,
                cwd=str(PROJECT_ROOT),
            )
        last_line = (result.stdout.strip().splitlines() or [""])[-1]
        sync_msg_slot.info(last_line or result.stderr[:200] or "done")
        # invalidate cached resources / re-fetch dimension lists
        st.cache_data.clear()

    # always refresh view (cheap) so prices.csv edits take effect
    refresh_view(conn)

    # ----- date range -----
    min_d, max_d = date_bounds(conn)
    today = date.today()
    if min_d is None:
        st.sidebar.warning("No data yet. Click Refresh.")
        return Filters(date_from=today - timedelta(days=29), date_to=today), {"unpriced": []}
    default_to = max_d
    default_from = max(min_d, max_d - timedelta(days=29))

    dr = st.sidebar.date_input(
        "Date range",
        value=(default_from, default_to),
        min_value=min_d,
        max_value=max_d,
    )
    if isinstance(dr, tuple) and len(dr) == 2:
        date_from, date_to = dr
    else:
        date_from, date_to = default_from, default_to

    # quick presets
    cols = st.sidebar.columns(4)
    presets = {"7d": 6, "30d": 29, "90d": 89, "MTD": None}
    for col, (label, days) in zip(cols, presets.items()):
        if col.button(label, width="stretch", key=f"preset_{label}"):
            end = max_d
            if label == "MTD":
                start = end.replace(day=1)
            else:
                start = end - timedelta(days=days)
            st.session_state["_date_override"] = (max(start, min_d), end)
            st.rerun()
    if "_date_override" in st.session_state:
        date_from, date_to = st.session_state.pop("_date_override")

    # ----- project / model -----
    projects = distinct_projects(conn)
    project_options = ["(all)"] + projects
    project_labels = {"(all)": "(all)"} | {p: project_label(p, 40) for p in projects}
    project_sel = st.sidebar.selectbox(
        "Project",
        project_options,
        index=0,
        format_func=lambda p: project_labels.get(p, p),
    )
    models = distinct_models(conn)
    model_sel = st.sidebar.selectbox("Model", ["(all)"] + models, index=0)

    # ----- footer info -----
    n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    last_parsed = conn.execute(
        "SELECT MAX(last_parsed_at) FROM files"
    ).fetchone()[0]
    st.sidebar.markdown("---")
    st.sidebar.caption(
        f"{n_files} session files indexed  \n"
        f"Last sync: {last_parsed or 'never'}"
    )
    unpriced = unpriced_models(conn)
    if unpriced:
        st.sidebar.caption(f"⚠ Unpriced models: {', '.join(unpriced)} — edit prices.csv")

    f = Filters(
        date_from=date_from,
        date_to=date_to,
        project=None if project_sel == "(all)" else project_sel,
        model=None if model_sel == "(all)" else model_sel,
    )
    return f, {"unpriced": unpriced, "date_from": date_from, "date_to": date_to}


# ---------- tabs ----------

def tab_overview(conn, f: Filters):
    t = totals(conn, f)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Cost", fmt_usd(t["cost_usd"]))
    c2.metric("Total tokens", fmt_int(t["total_tokens"]))
    c3.metric("Sessions", fmt_int(t["session_count"]))
    cache_pct = (t["cache_read"] / t["input_side_tokens"] * 100) if t["input_side_tokens"] else 0
    c4.metric("Cache hit", f"{cache_pct:.1f}%",
              help="cache_read ÷ (input + cache_read + cache_create)")

    df = daily_cost_by_model(conn, f)
    if df.empty:
        st.info("No data in range.")
        return
    df["day"] = pd.to_datetime(df["day"])
    fig = px.bar(df, x="day", y="cost_usd", color="model",
                 title="Cost per day by model",
                 labels={"cost_usd": "USD", "day": ""})
    fig.update_layout(height=380, legend_title="")
    st.plotly_chart(fig, width="stretch")

    # cache hit rate gauge
    fig2 = go.Figure(go.Indicator(
        mode="gauge+number",
        value=cache_pct,
        number={"suffix": "%"},
        gauge={"axis": {"range": [0, 100]},
               "bar": {"color": "#4c78a8"},
               "steps": [{"range": [0, 50], "color": "#fce8d4"},
                         {"range": [50, 80], "color": "#fef3c7"},
                         {"range": [80, 100], "color": "#d1fae5"}]},
        title={"text": "Cache hit rate"},
    ))
    fig2.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=20))
    st.plotly_chart(fig2, width="stretch")


def tab_time(conn, f: Filters):
    idle = st.slider("Idle gap threshold (minutes)", 1, 30, 5,
                     help="A gap between messages larger than this is treated as idle and excluded from active time.")
    df = daily_active_hours(conn, f, idle_gap_minutes=idle)
    if df.empty:
        st.info("No data.")
        return

    df["day"] = pd.to_datetime(df["day"])
    df_long = df.melt(id_vars="day", value_vars=["active_hours", "wall_hours"],
                      var_name="kind", value_name="hours")
    fig = px.bar(df_long, x="day", y="hours", color="kind",
                 barmode="group",
                 labels={"hours": "hours", "day": ""},
                 title="Active vs wall-clock hours per day",
                 color_discrete_map={"active_hours": "#4c78a8", "wall_hours": "#c7d3e0"})
    fig.update_layout(height=360, legend_title="")
    st.plotly_chart(fig, width="stretch")

    # heatmap
    h = hour_of_day_heatmap(conn, f)
    dow_labels = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    grid = pd.DataFrame(0, index=range(7), columns=range(24))
    for _, row in h.iterrows():
        grid.at[int(row["dow"]), int(row["hour"])] = int(row["messages"])
    fig2 = px.imshow(
        grid.values,
        labels=dict(x="Hour of day", y="Day of week", color="Messages"),
        x=list(range(24)),
        y=dow_labels,
        aspect="auto",
        color_continuous_scale="Blues",
    )
    fig2.update_layout(title="When you work (messages by hour × weekday)", height=320)
    st.plotly_chart(fig2, width="stretch")

    # today timeline
    today = f.date_to or date.today()
    st.subheader(f"Sessions on {today}")
    tl = session_timeline(conn, f, today)
    if tl.empty:
        st.caption("No sessions today.")
    else:
        tl["start_ts"] = pd.to_datetime(tl["start_ts"])
        tl["end_ts"] = pd.to_datetime(tl["end_ts"])
        tl["label"] = tl["project_path"].apply(lambda p: project_label(p, 28))
        fig3 = px.timeline(tl, x_start="start_ts", x_end="end_ts", y="label",
                           color="label", hover_data=["session_id", "messages"])
        fig3.update_yaxes(autorange="reversed")
        fig3.update_layout(height=max(220, 40 * len(tl)), showlegend=False)
        st.plotly_chart(fig3, width="stretch")

    # duration histogram
    sd = session_duration_histogram(conn, f)
    if not sd.empty:
        fig4 = px.histogram(sd, x="duration_minutes", nbins=40,
                            title="Session duration distribution (minutes)")
        fig4.update_layout(height=300)
        st.plotly_chart(fig4, width="stretch")


def tab_projects(conn, f: Filters):
    df = by_project(conn, f)
    if df.empty:
        st.info("No data.")
        return
    df_disp = df.copy()
    df_disp["project"] = df_disp["project_path"].apply(lambda p: project_label(p, 40))
    df_disp = df_disp[["project", "cost_usd", "tokens", "messages", "sessions", "project_path"]]
    df_disp.columns = ["project", "cost (USD)", "tokens", "messages", "sessions", "full path"]
    st.dataframe(df_disp, width="stretch", hide_index=True,
                 column_config={
                     "cost (USD)": st.column_config.NumberColumn(format="$%.2f"),
                     "tokens": st.column_config.NumberColumn(format="%d"),
                 })

    daily = daily_cost_by_project(conn, f)
    if daily.empty:
        return
    daily["day"] = pd.to_datetime(daily["day"])
    daily["project"] = daily["project_path"].apply(lambda p: project_label(p, 28))
    fig = px.bar(daily, x="day", y="cost_usd", color="project",
                 title="Daily cost by project",
                 labels={"cost_usd": "USD", "day": ""})
    fig.update_layout(height=400, legend_title="")
    st.plotly_chart(fig, width="stretch")


def tab_models(conn, f: Filters):
    df = by_model(conn, f)
    if df.empty:
        st.info("No data.")
        return

    # token type breakdown
    token_cols = ["input_tokens", "output_tokens", "cache_read",
                  "cache_create_5m", "cache_create_1h"]
    df_long = df.melt(id_vars="model", value_vars=token_cols,
                      var_name="token_type", value_name="tokens")
    fig = px.bar(df_long, x="model", y="tokens", color="token_type",
                 title="Token usage by model",
                 labels={"tokens": "tokens", "model": ""})
    fig.update_layout(height=380, legend_title="")
    st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        fig2 = px.bar(df.sort_values("cost_usd", ascending=True),
                      x="cost_usd", y="model", orientation="h",
                      title="Cost by model",
                      labels={"cost_usd": "USD", "model": ""})
        fig2.update_layout(height=300)
        st.plotly_chart(fig2, width="stretch")
    with c2:
        df_eff = df.copy()
        df_eff["total_tokens"] = df_eff[token_cols].sum(axis=1)
        df_eff["usd_per_mtok"] = df_eff["cost_usd"] / df_eff["total_tokens"] * 1e6
        df_eff = df_eff.replace([float("inf"), float("-inf")], 0).fillna(0)
        st.dataframe(
            df_eff[["model", "total_tokens", "cost_usd", "usd_per_mtok", "messages"]],
            width="stretch", hide_index=True,
            column_config={
                "cost_usd": st.column_config.NumberColumn("cost (USD)", format="$%.2f"),
                "usd_per_mtok": st.column_config.NumberColumn("$/M token (blended)", format="$%.3f"),
                "total_tokens": st.column_config.NumberColumn(format="%d"),
            },
        )


def tab_actions(conn, f: Filters):
    df = tool_calls_by_day(conn, f)
    if df.empty:
        st.info("No tool calls in range.")
        return
    df["day"] = pd.to_datetime(df["day"])

    fig = px.bar(df, x="day", y="calls", color="tool_name",
                 title="Tool calls per day",
                 labels={"calls": "calls", "day": ""})
    fig.update_layout(height=380, legend_title="")
    st.plotly_chart(fig, width="stretch")

    # rejection rate per day
    daily = df.groupby("day", as_index=False).agg(calls=("calls", "sum"),
                                                  rejected=("rejected", "sum"))
    daily["rejection_rate_pct"] = (daily["rejected"] / daily["calls"] * 100).fillna(0)
    c1, c2 = st.columns(2)
    with c1:
        fig2 = px.line(daily, x="day", y="rejection_rate_pct",
                       markers=True, title="Rejection rate (%)",
                       labels={"rejection_rate_pct": "%", "day": ""})
        fig2.update_layout(height=300)
        st.plotly_chart(fig2, width="stretch")
    with c2:
        pm = permission_mode_breakdown(conn, f)
        if not pm.empty:
            fig3 = px.pie(pm, names="permission_mode", values="calls",
                          title="Permission mode mix", hole=0.4)
            fig3.update_layout(height=300)
            st.plotly_chart(fig3, width="stretch")

    # estimated approvals: tool calls with permission_mode=default and not rejected
    est = conn.execute("""
        SELECT ts::DATE AS day,
               SUM(CASE WHEN permission_mode = 'default' AND NOT rejected THEN 1 ELSE 0 END) AS estimated_approvals,
               SUM(CASE WHEN permission_mode != 'default' AND NOT rejected THEN 1 ELSE 0 END) AS auto_approved,
               SUM(CASE WHEN rejected THEN 1 ELSE 0 END) AS rejected
        FROM tool_uses
        WHERE ts BETWEEN ? AND ?
        GROUP BY 1
        ORDER BY 1
    """, [f.date_from, f.date_to]).fetchdf()
    if not est.empty:
        est["day"] = pd.to_datetime(est["day"])
        est_long = est.melt(id_vars="day", var_name="outcome", value_name="count")
        fig4 = px.bar(est_long, x="day", y="count", color="outcome",
                      title="Estimated approvals per day (default mode = clicked yes)",
                      labels={"count": "tool calls", "day": ""},
                      color_discrete_map={"estimated_approvals": "#4c78a8",
                                          "auto_approved": "#9ecae9",
                                          "rejected": "#e15759"})
        fig4.update_layout(height=360, legend_title="")
        st.plotly_chart(fig4, width="stretch")
        st.caption(
            "‘estimated_approvals’ counts tool calls made while permissionMode=default — "
            "those would have shown a Yes/No prompt. Doesn’t account for per-tool rules in settings.json."
        )


def tab_sessions(conn, f: Filters):
    df = sessions_table(conn, f)
    if df.empty:
        st.info("No sessions in range.")
        return
    df["project"] = df["project_path"].apply(lambda p: project_label(p, 30))
    df_disp = df[[
        "start_ts", "project", "entrypoint", "duration_minutes",
        "messages", "tool_calls", "rejected", "tokens", "cost_usd", "session_id",
    ]].copy()
    df_disp["start_ts"] = pd.to_datetime(df_disp["start_ts"])
    st.dataframe(
        df_disp,
        width="stretch",
        hide_index=True,
        column_config={
            "start_ts": st.column_config.DatetimeColumn("start", format="YYYY-MM-DD HH:mm"),
            "duration_minutes": st.column_config.NumberColumn("duration (min)", format="%.1f"),
            "cost_usd": st.column_config.NumberColumn("cost (USD)", format="$%.2f"),
            "tokens": st.column_config.NumberColumn(format="%d"),
            "messages": st.column_config.NumberColumn(format="%d"),
            "tool_calls": st.column_config.NumberColumn("tools", format="%d"),
            "rejected": st.column_config.NumberColumn("rej", format="%d"),
            "session_id": st.column_config.TextColumn(width="small"),
        },
    )
    st.caption(f"{len(df)} sessions · click a column header to sort")


# ---------- main ----------

def main():
    conn = get_conn()
    f, meta = render_sidebar(conn)

    st.title("📊 Claude Code usage")
    has_data = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] > 0
    if not has_data:
        st.warning("No data yet. Click **↻ Refresh data** in the sidebar to parse transcripts from `~/.claude/projects/`.")
        return

    tabs = st.tabs(["Overview", "Time", "Projects", "Models", "Actions", "Sessions"])
    with tabs[0]:
        tab_overview(conn, f)
    with tabs[1]:
        tab_time(conn, f)
    with tabs[2]:
        tab_projects(conn, f)
    with tabs[3]:
        tab_models(conn, f)
    with tabs[4]:
        tab_actions(conn, f)
    with tabs[5]:
        tab_sessions(conn, f)


if __name__ == "__main__":
    main()
