from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib.config import claude_home, db_path
from lib.db import connect, reset_prices
from lib.i18n import LANGS, get_lang, set_lang, t
from lib.pricing import costed_messages_view, load_prices_csv, unpriced_models
from parse import sync as parse_sync
from lib.queries import (
    Filters,
    approvals_by_day,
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
    turn_durations,
)

PROJECT_ROOT = Path(__file__).parent
DB_PATH = db_path()
CLAUDE_HOME = claude_home()
PRICES_CSV = PROJECT_ROOT / "prices.csv"

st.set_page_config(page_title="Claude Code usage", layout="wide", page_icon="📊")

if "_lang" not in st.session_state:
    st.session_state["_lang"] = get_lang()



@st.cache_resource
def get_conn() -> duckdb.DuckDBPyConnection:
    conn = connect(DB_PATH)
    return conn


def refresh_view(conn: duckdb.DuckDBPyConnection) -> None:
    rows = load_prices_csv(PRICES_CSV)
    reset_prices(conn, rows)
    costed_messages_view(conn)


def project_label(path: str | None, max_len: int = 32) -> str:
    if not path:
        return t("label.unknown")
    name = Path(path).name or path
    return name if len(name) <= max_len else "…" + name[-(max_len - 1):]


def fmt_usd(x: float) -> str:
    return f"${x:,.2f}"


def fmt_int(x: int | float) -> str:
    return f"{int(x):,}"


def _daily_xaxis(fig, days_series=None) -> None:
    # For short spans, force whole-day ticks so sub-day auto-ticks don't
    # render the same date twice under tickformat="%Y-%m-%d".
    fig.update_xaxes(type="date", tickformat="%Y-%m-%d")
    if days_series is None:
        return
    days = sorted(pd.to_datetime(pd.Series(days_series)).dt.normalize().unique())
    if not days:
        return
    span_days = (pd.Timestamp(days[-1]) - pd.Timestamp(days[0])).days + 1
    if span_days <= 14:
        fig.update_xaxes(
            range=[pd.Timestamp(days[0]) - pd.Timedelta("12h"),
                   pd.Timestamp(days[-1]) + pd.Timedelta("12h")],
            dtick=86400000.0,
        )


def render_sidebar(conn) -> tuple[Filters, dict]:
    st.sidebar.title(t("app.title"))

    lang_codes = list(LANGS.keys())
    chosen = st.sidebar.radio(
        t("sidebar.lang"),
        options=lang_codes,
        format_func=lambda c: LANGS[c],
        index=lang_codes.index(st.session_state["_lang"]),
        horizontal=True,
        key="_lang_radio",
        label_visibility="collapsed",
    )
    if chosen != st.session_state["_lang"]:
        st.session_state["_lang"] = chosen
        set_lang(chosen)
        st.rerun()

    sync_msg_slot = st.sidebar.empty()
    if st.sidebar.button(t("sidebar.refresh"), width="stretch"):
        with st.spinner(t("sidebar.parsing")):
            try:
                stats = parse_sync(
                    db_path=DB_PATH,
                    claude_home=CLAUDE_HOME,
                    verbose=False,
                )
                msg = t("sidebar.sync_result", **stats)
            except Exception as e:
                msg = t("sidebar.sync_error", e=e)
        sync_msg_slot.info(msg)
        st.session_state.pop("_date_range", None)
        st.session_state.pop("_last_dr", None)

    refresh_view(conn)

    min_d, max_d = date_bounds(conn)
    today = date.today()
    if min_d is None:
        st.sidebar.warning(t("sidebar.no_data"))
        return Filters(date_from=today - timedelta(days=29), date_to=today), {"unpriced": []}
    default_to = max_d
    default_from = max(min_d, max_d - timedelta(days=29))

    min_v = min(min_d, today - timedelta(days=365))
    max_v = max(max_d, today)

    # Preset must update session_state before the widget renders.
    if "_date_override" in st.session_state:
        st.session_state["_date_range"] = st.session_state.pop("_date_override")
    elif "_date_range" not in st.session_state:
        st.session_state["_date_range"] = (default_from, default_to)
    stored = st.session_state["_date_range"]
    if not isinstance(stored, tuple) or not stored or any(d < min_v or d > max_v for d in stored):
        st.session_state["_date_range"] = (default_from, default_to)

    dr = st.sidebar.date_input(
        t("sidebar.date_range"),
        min_value=min_v,
        max_value=max_v,
        key="_date_range",
    )
    # Mid-selection returns a 1-tuple; keep the previous valid range.
    if isinstance(dr, tuple) and len(dr) == 2:
        date_from, date_to = dr
        st.session_state["_last_dr"] = (date_from, date_to)
    elif "_last_dr" in st.session_state:
        date_from, date_to = st.session_state["_last_dr"]
    else:
        date_from, date_to = default_from, default_to

    presets = {"7d": 6, "30d": 29, "90d": 89, "MTD": None}
    preset_items = list(presets.items())
    for row_items in [preset_items[:2], preset_items[2:]]:
        for col, (label, days) in zip(st.sidebar.columns(2), row_items):
            if col.button(label, width="stretch", key=f"preset_{label}"):
                end = max_d
                if label == "MTD":
                    start = end.replace(day=1)
                else:
                    start = end - timedelta(days=days)
                st.session_state["_date_override"] = (start, end)
                st.rerun()

    all_label = t("sidebar.all")
    projects = distinct_projects(conn)
    project_options = [all_label] + projects
    project_labels = {all_label: all_label} | {p: project_label(p, 40) for p in projects}
    project_sel = st.sidebar.selectbox(
        t("sidebar.project"),
        project_options,
        index=0,
        format_func=lambda p: project_labels.get(p, p),
    )
    models = distinct_models(conn)
    model_sel = st.sidebar.selectbox(
        t("sidebar.model"),
        [all_label] + models,
        index=0,
        format_func=lambda m: m if m == all_label else m.replace("claude-", "").replace("-20", " · 20"),
    )

    n_files = conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    last_parsed = conn.execute(
        "SELECT MAX(last_parsed_at) FROM files"
    ).fetchone()[0]
    if last_parsed:
        last_parsed_str = last_parsed.astimezone().strftime("%Y-%m-%d %H:%M")
    else:
        last_parsed_str = t("sidebar.never")
    st.sidebar.markdown("---")
    st.sidebar.caption(
        t("sidebar.indexed", n=n_files)
        + "  \n"
        + t("sidebar.last_sync", ts=last_parsed_str)
    )
    unpriced = unpriced_models(conn)
    if unpriced:
        st.sidebar.caption(t("sidebar.unpriced", m=", ".join(unpriced)))

    f = Filters(
        date_from=date_from,
        date_to=date_to,
        project=None if project_sel == all_label else project_sel,
        model=None if model_sel == all_label else model_sel,
    )
    return f, {"unpriced": unpriced, "date_from": date_from, "date_to": date_to}



def tab_overview(conn, f: Filters):
    tot = totals(conn, f)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(t("metric.cost"), fmt_usd(tot["cost_usd"]))
    c2.metric(t("metric.total_tokens"), fmt_int(tot["total_tokens"]))
    c3.metric(t("metric.sessions"), fmt_int(tot["session_count"]))
    cache_pct = (tot["cache_read"] / tot["input_side_tokens"] * 100) if tot["input_side_tokens"] else 0
    c4.metric(t("metric.cache_hit"), f"{cache_pct:.1f}%",
              help=t("metric.cache_hit_help"))

    df = daily_cost_by_model(conn, f)
    if df.empty:
        st.info(t("label.no_data_range"))
        return
    df["day"] = pd.to_datetime(df["day"])
    fig = px.bar(df, x="day", y="cost_usd", color="model",
                 title=t("chart.cost_per_day_by_model"),
                 labels={"cost_usd": t("label.usd"), "day": ""})
    fig.update_layout(height=380, legend_title="")
    _daily_xaxis(fig, df["day"])
    st.plotly_chart(fig, width="stretch")

    fig2 = go.Figure(go.Indicator(
        mode="gauge+number",
        value=cache_pct,
        number={"suffix": "%"},
        gauge={"axis": {"range": [0, 100]},
               "bar": {"color": "#4c78a8"},
               "steps": [{"range": [0, 50], "color": "#fce8d4"},
                         {"range": [50, 80], "color": "#fef3c7"},
                         {"range": [80, 100], "color": "#d1fae5"}]},
        title={"text": t("chart.cache_hit_rate")},
    ))
    fig2.update_layout(height=280, margin=dict(l=20, r=20, t=40, b=20))
    st.plotly_chart(fig2, width="stretch")


def tab_time(conn, f: Filters):
    idle = st.slider(t("label.idle_slider"), 1, 30, 5, help=t("label.idle_help"))
    df = daily_active_hours(conn, f, idle_gap_minutes=idle)
    if df.empty:
        st.info(t("label.no_data"))
        return

    df["day"] = pd.to_datetime(df["day"])
    df_long = df.melt(id_vars="day", value_vars=["active_hours", "wall_hours"],
                      var_name="kind", value_name="hours")
    kind_map = {"active_hours": t("tt.active_hours"), "wall_hours": t("tt.wall_hours")}
    df_long["kind"] = df_long["kind"].map(kind_map)
    fig = px.bar(df_long, x="day", y="hours", color="kind",
                 barmode="group",
                 labels={"hours": t("label.hours"), "day": ""},
                 title=t("chart.active_vs_wall"),
                 color_discrete_map={kind_map["active_hours"]: "#4c78a8",
                                     kind_map["wall_hours"]: "#c7d3e0"})
    fig.update_layout(height=360, legend_title="")
    _daily_xaxis(fig, df_long["day"])
    st.plotly_chart(fig, width="stretch")

    h = hour_of_day_heatmap(conn, f)
    dow_labels = [t(f"dow.{d}") for d in ("sun", "mon", "tue", "wed", "thu", "fri", "sat")]
    grid = pd.DataFrame(0, index=range(7), columns=range(24))
    for _, row in h.iterrows():
        grid.at[int(row["dow"]), int(row["hour"])] = int(row["messages"])
    fig2 = px.imshow(
        grid.values,
        labels=dict(x=t("label.hour_of_day"), y=t("label.day_of_week"), color=t("label.messages")),
        x=list(range(24)),
        y=dow_labels,
        aspect="auto",
        color_continuous_scale="Blues",
    )
    fig2.update_layout(title=t("chart.when_you_work"), height=320)
    st.plotly_chart(fig2, width="stretch")

    default_day = f.date_to or date.today()
    min_day = f.date_from or default_day
    max_day = f.date_to or default_day
    if "_timeline_day" not in st.session_state:
        st.session_state["_timeline_day"] = default_day
    else:
        stored = st.session_state["_timeline_day"]
        if not isinstance(stored, date) or stored < min_day or stored > max_day:
            st.session_state["_timeline_day"] = default_day
    selected_day = st.date_input(
        t("label.timeline_day"),
        min_value=min_day,
        max_value=max_day,
        key="_timeline_day",
    )
    st.subheader(t("chart.sessions_on", date=selected_day))
    tl = session_timeline(conn, f, selected_day)
    if tl.empty:
        st.caption(t("label.no_sessions_on_day", date=selected_day))
    else:
        tl["start_ts"] = pd.to_datetime(tl["start_ts"])
        tl["end_ts"] = pd.to_datetime(tl["end_ts"])
        tl["label"] = tl["project_path"].apply(lambda p: project_label(p, 28))
        fig3 = px.timeline(tl, x_start="start_ts", x_end="end_ts", y="label",
                           color="label", hover_data=["session_id", "messages"])
        fig3.update_yaxes(autorange="reversed")
        fig3.update_layout(height=max(220, 40 * len(tl)), showlegend=False)
        st.plotly_chart(fig3, width="stretch")

    sd = session_duration_histogram(conn, f)
    if not sd.empty:
        fig4 = px.histogram(sd, x="duration_minutes", nbins=40,
                            title=t("chart.duration_dist"))
        fig4.update_layout(height=300)
        st.plotly_chart(fig4, width="stretch")

    # Turn durations have no model linkage — skip the chart when a model
    # filter is active to avoid showing data that ignores the filter.
    if f.model is None:
        td = turn_durations(conn, f)
        if not td.empty:
            p50 = td["duration_sec"].median()
            p95 = td["duration_sec"].quantile(0.95)
            fig5 = px.histogram(td, x="duration_sec", nbins=40,
                                title=t("chart.turn_duration_dist"))
            fig5.update_layout(height=300)
            st.plotly_chart(fig5, width="stretch")
            st.caption(t("label.turn_summary", p50=f"{p50:.1f}", p95=f"{p95:.1f}", n=len(td)))


def tab_projects(conn, f: Filters):
    df = by_project(conn, f)
    if df.empty:
        st.info(t("label.no_data"))
        return
    df_disp = df.copy()
    df_disp["project"] = df_disp["project_path"].apply(lambda p: project_label(p, 40))
    df_disp = df_disp[["project", "cost_usd", "tokens", "messages", "sessions", "project_path"]]
    df_disp.columns = [
        t("col.project"), t("col.cost_usd"), t("col.tokens"),
        t("col.messages"), t("col.sessions"), t("col.full_path"),
    ]
    st.dataframe(df_disp, width="stretch", hide_index=True,
                 column_config={
                     t("col.cost_usd"): st.column_config.NumberColumn(format="$%.2f"),
                     t("col.tokens"): st.column_config.NumberColumn(format="%d"),
                 })

    daily = daily_cost_by_project(conn, f)
    if daily.empty:
        return
    daily["day"] = pd.to_datetime(daily["day"])
    daily["project"] = daily["project_path"].apply(lambda p: project_label(p, 28))
    fig = px.bar(daily, x="day", y="cost_usd", color="project",
                 title=t("chart.daily_cost_by_project"),
                 labels={"cost_usd": t("label.usd"), "day": ""})
    fig.update_layout(height=400, legend_title="")
    _daily_xaxis(fig, daily["day"])
    st.plotly_chart(fig, width="stretch")


def tab_models(conn, f: Filters):
    df = by_model(conn, f)
    if df.empty:
        st.info(t("label.no_data"))
        return

    token_cols = ["input_tokens", "output_tokens", "cache_read",
                  "cache_create_5m", "cache_create_1h"]
    df_long = df.melt(id_vars="model", value_vars=token_cols,
                      var_name="token_type", value_name="tokens")
    tt_map = {
        "input_tokens": t("tt.input"),
        "output_tokens": t("tt.output"),
        "cache_read": t("tt.cache_read"),
        "cache_create_5m": t("tt.cache_create_5m"),
        "cache_create_1h": t("tt.cache_create_1h"),
    }
    df_long["token_type"] = df_long["token_type"].map(tt_map)
    fig = px.bar(df_long, x="model", y="tokens", color="token_type",
                 title=t("chart.tokens_by_model"),
                 labels={"tokens": t("label.tokens"), "model": ""})
    fig.update_layout(height=380, legend_title="")
    st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    with c1:
        fig2 = px.bar(df.sort_values("cost_usd", ascending=True),
                      x="cost_usd", y="model", orientation="h",
                      title=t("chart.cost_by_model"),
                      labels={"cost_usd": t("label.usd"), "model": ""})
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
                "cost_usd": st.column_config.NumberColumn(t("col.cost_usd"), format="$%.2f"),
                "usd_per_mtok": st.column_config.NumberColumn(t("col.usd_per_mtok"), format="$%.3f"),
                "total_tokens": st.column_config.NumberColumn(t("col.total_tokens"), format="%d"),
            },
        )


def tab_actions(conn, f: Filters):
    df = tool_calls_by_day(conn, f)
    if df.empty:
        st.info(t("label.no_tool_calls"))
        return
    df["day"] = pd.to_datetime(df["day"])

    fig = px.bar(df, x="day", y="calls", color="tool_name",
                 title=t("chart.tool_calls_per_day"),
                 labels={"calls": t("label.calls"), "day": ""})
    fig.update_layout(height=380, legend_title="")
    _daily_xaxis(fig, df["day"])
    st.plotly_chart(fig, width="stretch")

    daily = df.groupby("day", as_index=False).agg(calls=("calls", "sum"),
                                                  rejected=("rejected", "sum"))
    daily["rejection_rate_pct"] = (daily["rejected"] / daily["calls"] * 100).fillna(0)
    c1, c2 = st.columns(2)
    with c1:
        fig2 = px.line(daily, x="day", y="rejection_rate_pct",
                       markers=True, title=t("chart.rejection_rate"),
                       labels={"rejection_rate_pct": "%", "day": ""})
        fig2.update_layout(height=300, yaxis_range=[0, max(5, daily["rejection_rate_pct"].max() * 1.2)])
        _daily_xaxis(fig2, daily["day"])
        st.plotly_chart(fig2, width="stretch")
    with c2:
        pm = permission_mode_breakdown(conn, f)
        if not pm.empty:
            pm = pm.copy()
            pm["permission_mode"] = pm["permission_mode"].apply(
                lambda m: t(f"pm.{m}") if t(f"pm.{m}") != f"pm.{m}" else m
            )
            fig3 = px.pie(pm, names="permission_mode", values="calls",
                          title=t("chart.permission_mode_mix"), hole=0.4)
            fig3.update_layout(height=300)
            st.plotly_chart(fig3, width="stretch")

    est = approvals_by_day(conn, f)
    if not est.empty:
        est["day"] = pd.to_datetime(est["day"])
        est_long = est.melt(id_vars="day", var_name="outcome", value_name="count")
        outcome_map = {
            "estimated_approvals": t("outcome.estimated_approvals"),
            "auto_approved": t("outcome.auto_approved"),
            "rejected": t("outcome.rejected"),
        }
        est_long["outcome"] = est_long["outcome"].map(outcome_map)
        fig4 = px.bar(est_long, x="day", y="count", color="outcome",
                      title=t("chart.estimated_approvals"),
                      labels={"count": t("label.tool_calls"), "day": ""},
                      color_discrete_map={outcome_map["estimated_approvals"]: "#4c78a8",
                                          outcome_map["auto_approved"]: "#9ecae9",
                                          outcome_map["rejected"]: "#e15759"})
        fig4.update_layout(height=360, legend_title="")
        _daily_xaxis(fig4, est_long["day"])
        st.plotly_chart(fig4, width="stretch")
        st.caption(t("label.approvals_caption"))


def tab_sessions(conn, f: Filters):
    df = sessions_table(conn, f)
    if df.empty:
        st.info(t("label.no_sessions"))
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
            "start_ts": st.column_config.DatetimeColumn(t("col.start"), format="YYYY-MM-DD HH:mm"),
            "duration_minutes": st.column_config.NumberColumn(t("col.duration"), format="%.1f"),
            "cost_usd": st.column_config.NumberColumn(t("col.cost_usd"), format="$%.2f"),
            "tokens": st.column_config.NumberColumn(format="%d"),
            "messages": st.column_config.NumberColumn(format="%d"),
            "tool_calls": st.column_config.NumberColumn(t("col.tools"), format="%d"),
            "rejected": st.column_config.NumberColumn(t("col.rej"), format="%d"),
            "session_id": st.column_config.TextColumn(width="small"),
        },
    )
    st.caption(t("label.sessions_caption", n=len(df)))



def main():
    conn = get_conn()
    f, meta = render_sidebar(conn)

    st.title("📊 " + t("app.title"))
    has_data = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] > 0
    if not has_data:
        st.warning(t("label.warn_no_data"))
        return

    tabs = st.tabs([t("tab.overview"), t("tab.time"), t("tab.projects"),
                    t("tab.models"), t("tab.actions"), t("tab.sessions")])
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
