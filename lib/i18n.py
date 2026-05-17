from __future__ import annotations

import streamlit as st

LANGS = {"en": "English", "th": "ไทย"}

# fmt: off
T: dict[str, dict[str, str]] = {
    "app.title":          {"en": "Claude Code usage",        "th": "การใช้งาน Claude Code"},
    "sidebar.refresh":    {"en": "↻ Refresh data",           "th": "↻ รีเฟรชข้อมูล"},
    "sidebar.parsing":    {"en": "Parsing transcripts…",     "th": "กำลังอ่านบันทึก…"},
    "sidebar.date_range": {"en": "Date range",               "th": "ช่วงวันที่"},
    "sidebar.project":    {"en": "Project",                  "th": "โปรเจกต์"},
    "sidebar.model":      {"en": "Model",                    "th": "โมเดล"},
    "sidebar.all":        {"en": "(all)",                    "th": "(ทั้งหมด)"},
    "sidebar.no_data":    {"en": "No data yet. Click Refresh.",
                           "th": "ยังไม่มีข้อมูล กด ↻ รีเฟรชข้อมูล"},
    "sidebar.indexed":    {"en": "{n} session files indexed",
                           "th": "เซสชันที่อ่านแล้ว {n} ไฟล์"},
    "sidebar.last_sync":  {"en": "Last sync: {ts}",          "th": "อัปเดตล่าสุด: {ts}"},
    "sidebar.never":      {"en": "never",                    "th": "ยังไม่เคย"},
    "sidebar.unpriced":   {"en": "⚠ Unpriced models: {m} — edit prices.csv",
                           "th": "⚠ ยังไม่มีราคาสำหรับโมเดล: {m} — แก้ไข prices.csv"},
    "sidebar.lang":       {"en": "Language",                 "th": "ภาษา"},
    "sidebar.sync_result": {"en": "scanned={scanned} parsed={parsed} skipped={skipped} messages={messages} ({seconds}s)",
                            "th": "สแกน={scanned} อ่านแล้ว={parsed} ข้าม={skipped} ข้อความ={messages} ({seconds} วินาที)"},
    "sidebar.sync_error": {"en": "error: {e}", "th": "ผิดพลาด: {e}"},

    "tab.overview":  {"en": "Overview",  "th": "ภาพรวม"},
    "tab.time":      {"en": "Time",      "th": "เวลา"},
    "tab.projects":  {"en": "Projects",  "th": "โปรเจกต์"},
    "tab.models":    {"en": "Models",    "th": "โมเดล"},
    "tab.actions":   {"en": "Actions",   "th": "การกระทำ"},
    "tab.sessions":  {"en": "Sessions",  "th": "เซสชัน"},

    "metric.cost":           {"en": "Cost",         "th": "ค่าใช้จ่าย"},
    "metric.total_tokens":   {"en": "Total tokens", "th": "โทเคนทั้งหมด"},
    "metric.sessions":       {"en": "Sessions",     "th": "เซสชัน"},
    "metric.cache_hit":      {"en": "Cache hit",    "th": "Cache hit"},
    "metric.cache_hit_help": {"en": "cache_read ÷ (input + cache_read + cache_create)",
                              "th": "cache_read ÷ (input + cache_read + cache_create)"},

    "chart.cost_per_day_by_model": {"en": "Cost per day by model",
                                    "th": "ค่าใช้จ่ายต่อวันแยกตามโมเดล"},
    "chart.cache_hit_rate":        {"en": "Cache hit rate",
                                    "th": "อัตรา Cache hit"},
    "chart.active_vs_wall":        {"en": "Active vs wall-clock hours per day",
                                    "th": "ชั่วโมงทำงานจริงเทียบกับเวลานาฬิกาต่อวัน"},
    "chart.when_you_work":         {"en": "When you work (messages by hour × weekday)",
                                    "th": "เวลาที่คุณทำงาน (ข้อความตามชั่วโมง × วันในสัปดาห์)"},
    "chart.sessions_on":           {"en": "Sessions on {date}",
                                    "th": "เซสชันวันที่ {date}"},
    "chart.duration_dist":         {"en": "Session duration distribution (minutes)",
                                    "th": "การกระจายของความยาวเซสชัน (นาที)"},
    "chart.turn_duration_dist":    {"en": "Turn duration distribution (seconds)",
                                    "th": "การกระจายของระยะเวลาต่อรอบ (วินาที)"},
    "label.turn_summary":          {"en": "median={p50}s · p95={p95}s · n={n} turns",
                                    "th": "ค่ากลาง={p50}วิ · p95={p95}วิ · ทั้งหมด {n} รอบ"},
    "chart.daily_cost_by_project": {"en": "Daily cost by project",
                                    "th": "ค่าใช้จ่ายรายวันแยกตามโปรเจกต์"},
    "chart.tokens_by_model":       {"en": "Token usage by model",
                                    "th": "การใช้โทเคนแยกตามโมเดล"},
    "chart.cost_by_model":         {"en": "Cost by model",
                                    "th": "ค่าใช้จ่ายแยกตามโมเดล"},
    "chart.tool_calls_per_day":    {"en": "Tool calls per day",
                                    "th": "จำนวนการเรียกใช้เครื่องมือต่อวัน"},
    "chart.rejection_rate":        {"en": "Rejection rate (%)",
                                    "th": "อัตราการปฏิเสธ (%)"},
    "chart.permission_mode_mix":   {"en": "Permission mode mix",
                                    "th": "สัดส่วนโหมดการอนุญาต"},
    "chart.estimated_approvals":   {"en": "Estimated approvals per day (default mode = clicked yes)",
                                    "th": "การกดอนุญาตโดยประมาณต่อวัน (โหมด default = กด Yes)"},

    "label.usd":               {"en": "USD",         "th": "USD"},
    "label.hours":             {"en": "hours",       "th": "ชั่วโมง"},
    "label.calls":             {"en": "calls",       "th": "ครั้ง"},
    "label.tokens":            {"en": "tokens",      "th": "โทเคน"},
    "label.messages":          {"en": "Messages",    "th": "ข้อความ"},
    "label.percent":           {"en": "%",           "th": "%"},
    "label.tool_calls":        {"en": "tool calls",  "th": "การเรียกเครื่องมือ"},
    "label.hour_of_day":       {"en": "Hour of day", "th": "ชั่วโมงในวัน"},
    "label.day_of_week":       {"en": "Day of week", "th": "วันในสัปดาห์"},
    "label.no_data":           {"en": "No data.",          "th": "ไม่มีข้อมูล"},
    "label.no_data_range":     {"en": "No data in range.", "th": "ไม่มีข้อมูลในช่วงนี้"},
    "label.no_tool_calls":     {"en": "No tool calls in range.",
                                "th": "ไม่มีการเรียกใช้เครื่องมือในช่วงนี้"},
    "label.no_sessions":       {"en": "No sessions in range.",
                                "th": "ไม่มีเซสชันในช่วงนี้"},
    "label.no_sessions_on_day": {"en": "No sessions on {date}.",
                                  "th": "ไม่มีเซสชันวันที่ {date}"},
    "label.idle_slider":       {"en": "Idle gap threshold (minutes)",
                                "th": "ระยะเวลาว่างที่ถือว่าหยุด (นาที)"},
    "label.idle_help":         {"en": "A gap between messages larger than this is treated as idle and excluded from active time.",
                                "th": "ช่วงห่างระหว่างข้อความที่มากกว่าค่านี้จะถือว่าหยุดและไม่นับเป็นเวลาทำงาน"},
    "label.unknown":           {"en": "(unknown)", "th": "(ไม่ทราบ)"},
    "label.sessions_caption":  {"en": "{n} sessions · click a column header to sort",
                                "th": "เซสชันทั้งหมด {n} รายการ · คลิกหัวคอลัมน์เพื่อเรียง"},
    "label.approvals_caption": {"en": "‘estimated_approvals’ counts tool calls made while permissionMode=default — those would have shown a Yes/No prompt. Doesn't account for per-tool rules in settings.json.",
                                "th": "‘estimated_approvals’ นับการเรียกเครื่องมือเมื่อ permissionMode=default — ซึ่งจะมีหน้าต่างถาม Yes/No ไม่ได้นับกฎเฉพาะเครื่องมือใน settings.json"},
    "label.warn_no_data":      {"en": "No data yet. Click **↻ Refresh data** in the sidebar to parse transcripts from `~/.claude/projects/`.",
                                "th": "ยังไม่มีข้อมูล กด **↻ รีเฟรชข้อมูล** ในแถบด้านข้างเพื่ออ่านบันทึกจาก `~/.claude/projects/`"},
    "label.timeline_day":      {"en": "Day", "th": "เลือกวัน"},

    "col.project":      {"en": "project",         "th": "โปรเจกต์"},
    "col.cost_usd":     {"en": "cost (USD)",      "th": "ค่าใช้จ่าย (USD)"},
    "col.tokens":       {"en": "tokens",          "th": "โทเคน"},
    "col.messages":     {"en": "messages",        "th": "ข้อความ"},
    "col.sessions":     {"en": "sessions",        "th": "เซสชัน"},
    "col.full_path":    {"en": "full path",       "th": "พาธเต็ม"},
    "col.start":        {"en": "start",           "th": "เริ่ม"},
    "col.duration":     {"en": "duration (min)",  "th": "ระยะเวลา (นาที)"},
    "col.tools":        {"en": "tools",           "th": "เครื่องมือ"},
    "col.rej":          {"en": "rej",             "th": "ปฏิเสธ"},
    "col.usd_per_mtok": {"en": "$/M token (blended)",
                         "th": "$ ต่อล้านโทเคน (รวม)"},
    "col.total_tokens": {"en": "total tokens",    "th": "โทเคนรวม"},

    "dow.sun": {"en": "Sun", "th": "อา"},
    "dow.mon": {"en": "Mon", "th": "จ"},
    "dow.tue": {"en": "Tue", "th": "อ"},
    "dow.wed": {"en": "Wed", "th": "พ"},
    "dow.thu": {"en": "Thu", "th": "พฤ"},
    "dow.fri": {"en": "Fri", "th": "ศ"},
    "dow.sat": {"en": "Sat", "th": "ส"},

    "tt.input":           {"en": "input_tokens",     "th": "input"},
    "tt.output":          {"en": "output_tokens",    "th": "output"},
    "tt.cache_read":      {"en": "cache_read",       "th": "cache_read"},
    "tt.cache_create_5m": {"en": "cache_create_5m",  "th": "cache_create_5m"},
    "tt.cache_create_1h": {"en": "cache_create_1h",  "th": "cache_create_1h"},
    "tt.active_hours":    {"en": "active_hours",     "th": "ชั่วโมงทำงาน"},
    "tt.wall_hours":      {"en": "wall_hours",       "th": "ชั่วโมงนาฬิกา"},

    "outcome.estimated_approvals": {"en": "estimated_approvals", "th": "ต้องอนุญาต (ประมาณ)"},
    "outcome.auto_approved":       {"en": "auto_approved",       "th": "อนุญาตอัตโนมัติ"},
    "outcome.rejected":            {"en": "rejected",            "th": "ปฏิเสธ"},

    "pm.default":            {"en": "default",            "th": "ถามทุกครั้ง (default)"},
    "pm.acceptEdits":        {"en": "acceptEdits",        "th": "อนุญาตแก้ไฟล์อัตโนมัติ"},
    "pm.plan":               {"en": "plan",               "th": "โหมดวางแผน"},
    "pm.auto":               {"en": "auto",               "th": "อัตโนมัติทั้งหมด"},
    "pm.bypassPermissions":  {"en": "bypassPermissions",  "th": "ข้ามการอนุญาตทั้งหมด"},
}
# fmt: on


def _detect_browser_lang() -> str:
    try:
        loc = (st.context.locale or "").lower()
    except Exception:
        loc = ""
    return "th" if loc.startswith("th") else "en"


def get_lang() -> str:
    qp = st.query_params.get("lang")
    if qp in LANGS:
        return qp
    return _detect_browser_lang()


def set_lang(lang: str) -> None:
    if lang not in LANGS:
        return
    st.query_params["lang"] = lang


def t(key: str, **kwargs) -> str:
    lang = st.session_state.get("_lang", "en")
    entry = T.get(key)
    if not entry:
        return key
    s = entry.get(lang) or entry.get("en") or key
    return s.format(**kwargs) if kwargs else s
