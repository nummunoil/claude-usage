# Claude Code Usage Dashboard

📊 A personal Streamlit dashboard for analyzing your Claude Code usage — costs, tokens, sessions, tool calls, and time patterns. Parses local JSONL transcripts; no data leaves your machine.

📊 Dashboard ส่วนตัวสำหรับวิเคราะห์การใช้งาน Claude Code — ค่าใช้จ่าย, โทเคน, เซสชัน, การเรียกใช้เครื่องมือ, และรูปแบบเวลา อ่านจาก JSONL transcript ในเครื่อง ข้อมูลไม่ออกจากเครื่องของคุณ

---

**[English](#english) · [ไทย](#ไทย)**

---

<a id="english"></a>
## English

### What it does

Parses `~/.claude/projects/*/*.jsonl` transcripts into a local DuckDB, then renders 6 dashboard tabs:

- **Overview** — total cost, tokens, sessions, cache hit rate; daily cost stacked by model
- **Time** — active hours vs wall-clock per day, hour-of-week heatmap, per-day session timeline, duration histogram
- **Projects** — cost/tokens/messages/sessions broken down per project (cwd path), plus daily-cost-by-project stack
- **Models** — token mix and blended $/Mtok per model
- **Actions** — tool calls per day, rejection rate, permission-mode mix, estimated user approvals
- **Sessions** — sortable table of every session with duration, tools, cost, and rejected count

All charts respect the sidebar filters: date range, project, model.

### Setup

```bash
# 1. Clone and enter
git clone <repo> claude-usage && cd claude-usage

# 2. Create venv and install deps
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. (Optional) configure per-machine paths
cp .env.example .env
# Edit .env if your Claude Code home isn't ~/.claude

# 4. Run
.venv/bin/streamlit run app.py
```

Open the URL Streamlit prints (typically <http://localhost:8501>). Click **↻ Refresh data** in the sidebar on first run to parse your transcripts into the DB.

### Configuration

`.env` (optional — defaults work on a stock macOS/Linux/WSL Claude Code install):

| Variable | Default | Purpose |
|---|---|---|
| `CLAUDE_HOME` | `~/.claude` | Where Claude Code stores transcripts. Also honors `CLAUDE_CONFIG_DIR`. |
| `DB_PATH` | `data/usage.duckdb` | Where the parsed DuckDB lives. Relative paths resolve against the project root. |

### Pricing

Edit `prices.csv` to update model prices (USD per 1M tokens). Columns:

```
model, input_per_mtok, output_per_mtok, cache_read_per_mtok, cache_create_5m_per_mtok, cache_create_1h_per_mtok
```

Unknown models surface in the sidebar as "Unpriced models" with $0 cost — add a row to fix.

### Language

The UI auto-detects browser locale (`th-*` → Thai, otherwise English). Switch manually with the sidebar radio or `?lang=th` / `?lang=en` in the URL.

### Project structure

```
app.py              Streamlit dashboard (sidebar, tabs, charts)
parse.py            CLI: incremental JSONL → DuckDB sync
prices.csv          Model price table (edit when Anthropic updates pricing)
lib/
  config.py         .env loading, path resolution
  db.py             DuckDB schema + connection
  parser.py         JSONL line-by-line parser
  pricing.py        prices.csv loader + messages_priced view
  queries.py        All dashboard SQL queries
  i18n.py           EN/TH translation dict
```

### CLI

Sync transcripts from the command line without launching the dashboard:

```bash
.venv/bin/python parse.py              # incremental
.venv/bin/python parse.py --force      # re-parse every file
.venv/bin/python parse.py --quiet      # no output
```

---

<a id="ไทย"></a>
## ไทย

### มันทำอะไร

อ่าน transcript JSONL ที่ `~/.claude/projects/*/*.jsonl` เข้า DuckDB ในเครื่อง แล้วแสดง 6 แท็บ:

- **ภาพรวม** — ค่าใช้จ่ายรวม, โทเคน, เซสชัน, อัตรา cache hit; กราฟค่าใช้จ่ายต่อวันแยกตามโมเดล
- **เวลา** — ชั่วโมงทำงานจริง vs เวลานาฬิกาต่อวัน, heatmap วัน × ชั่วโมง, timeline เซสชันต่อวัน, histogram ความยาวเซสชัน
- **โปรเจกต์** — ค่าใช้จ่าย/โทเคน/ข้อความ/เซสชัน แยกตามโปรเจกต์ (path ของ cwd) พร้อมกราฟค่าใช้จ่ายรายวัน
- **โมเดล** — สัดส่วนโทเคนและ $/ล้านโทเคนเฉลี่ย แยกตามโมเดล
- **การกระทำ** — จำนวนการเรียกเครื่องมือต่อวัน, อัตราการปฏิเสธ, สัดส่วน permission mode, ประมาณการ approval ของผู้ใช้
- **เซสชัน** — ตารางทุกเซสชันพร้อมระยะเวลา, จำนวน tool, ค่าใช้จ่าย, จำนวนที่ปฏิเสธ

ทุกกราฟใช้ filter ใน sidebar: ช่วงวันที่, โปรเจกต์, โมเดล

### ติดตั้ง

```bash
# 1. clone และเข้า directory
git clone <repo> claude-usage && cd claude-usage

# 2. สร้าง venv และติดตั้ง dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. (ทางเลือก) ตั้งค่าเฉพาะเครื่อง
cp .env.example .env
# แก้ .env ถ้า Claude Code ไม่ได้อยู่ที่ ~/.claude

# 4. รัน
.venv/bin/streamlit run app.py
```

เปิด URL ที่ Streamlit แสดง (ปกติ <http://localhost:8501>) ครั้งแรกกด **↻ รีเฟรชข้อมูล** ใน sidebar เพื่อให้แอปอ่าน transcript เข้า DB

### การตั้งค่า

`.env` (ทางเลือก — ค่า default ใช้ได้กับ macOS/Linux/WSL ที่ติดตั้ง Claude Code แบบมาตรฐาน):

| ตัวแปร | ค่า default | หน้าที่ |
|---|---|---|
| `CLAUDE_HOME` | `~/.claude` | path ที่ Claude Code เก็บ transcript รองรับ `CLAUDE_CONFIG_DIR` ด้วย |
| `DB_PATH` | `data/usage.duckdb` | path ของ DuckDB ที่ใช้เก็บข้อมูลที่ parse แล้ว path relative จะอ้างถึง project root |

### ราคา

แก้ `prices.csv` เพื่ออัปเดตราคาโมเดล (USD ต่อล้านโทเคน) คอลัมน์:

```
model, input_per_mtok, output_per_mtok, cache_read_per_mtok, cache_create_5m_per_mtok, cache_create_1h_per_mtok
```

โมเดลที่ไม่มีใน CSV จะโผล่ใน sidebar ว่า "ยังไม่มีราคาสำหรับโมเดล" และคิดค่าใช้จ่ายเป็น $0 — เพิ่ม row ใน CSV เพื่อแก้

### ภาษา

UI ตรวจ browser locale อัตโนมัติ (`th-*` → ไทย, อื่นๆ → อังกฤษ) เปลี่ยนภาษาเองได้ที่ radio ใน sidebar หรือใช้ `?lang=th` / `?lang=en` ใน URL

### โครงสร้างโปรเจกต์

```
app.py              Streamlit dashboard (sidebar, tabs, กราฟ)
parse.py            CLI: sync JSONL → DuckDB แบบ incremental
prices.csv          ตารางราคาโมเดล (แก้เมื่อ Anthropic ปรับราคา)
lib/
  config.py         โหลด .env และ resolve path
  db.py             DuckDB schema + connection
  parser.py         parser อ่าน JSONL ทีละบรรทัด
  pricing.py        โหลด prices.csv + สร้าง view messages_priced
  queries.py        SQL queries ทุกตัวของ dashboard
  i18n.py           dict แปลภาษา EN/TH
```

### CLI

sync transcript จาก command line โดยไม่ต้องเปิด dashboard:

```bash
.venv/bin/python parse.py              # incremental (อ่านเฉพาะไฟล์ที่เปลี่ยน)
.venv/bin/python parse.py --force      # parse ทุกไฟล์ใหม่ทั้งหมด
.venv/bin/python parse.py --quiet      # ไม่แสดง output
```
