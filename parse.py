#!/usr/bin/env python3
"""Incremental sync of Claude Code JSONL transcripts into DuckDB.

Skips files whose mtime hasn't changed since last parse. Runs full re-parse of a
file on change (cheap since they are small) and upserts rows by primary key.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import os
import sys
import time
from pathlib import Path

# allow running as `python parse.py` from project root
sys.path.insert(0, str(Path(__file__).parent))

from lib.db import connect
from lib.parser import parse_file


def claude_jsonl_files(claude_home: Path) -> list[Path]:
    pattern = str(claude_home / "projects" / "*" / "*.jsonl")
    return [Path(p) for p in glob.glob(pattern)]


def sync(db_path: Path, claude_home: Path, force: bool = False, verbose: bool = True) -> dict:
    conn = connect(db_path)
    files = claude_jsonl_files(claude_home)

    existing = {
        row[0]: row[1]
        for row in conn.execute("SELECT file_path, mtime FROM files").fetchall()
    }

    stats = {"scanned": len(files), "parsed": 0, "skipped": 0,
             "messages": 0, "tool_uses": 0, "turn_durations": 0}
    t0 = time.time()

    for fp in files:
        try:
            mtime = fp.stat().st_mtime
            size = fp.stat().st_size
        except OSError:
            continue

        prev_mtime = existing.get(str(fp))
        if not force and prev_mtime is not None and abs(prev_mtime - mtime) < 1e-6:
            stats["skipped"] += 1
            continue

        parsed = parse_file(fp)

        # upsert: delete-then-insert per file (simplest, primary keys handle it)
        if parsed.messages:
            conn.execute("DELETE FROM messages WHERE uuid IN (SELECT uuid FROM messages WHERE session_id = ?)",
                         [parsed.session_id])
            conn.executemany(
                """INSERT OR REPLACE INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        m["uuid"], m["ts"], m["session_id"], m["project_path"],
                        m["model"], m["input_tokens"], m["output_tokens"],
                        m["cache_read"], m["cache_create_5m"], m["cache_create_1h"],
                        m["service_tier"], m["entrypoint"], m["version"], m["git_branch"],
                        m["has_tool_use"], m["has_thinking"],
                    )
                    for m in parsed.messages
                ],
            )
        if parsed.tool_uses:
            conn.execute(
                "DELETE FROM tool_uses WHERE session_id = ?", [parsed.session_id]
            )
            conn.executemany(
                """INSERT OR REPLACE INTO tool_uses VALUES (?,?,?,?,?,?,?,?)""",
                [
                    (
                        t["tool_use_id"], t["ts"], t["session_id"], t["project_path"],
                        t["message_uuid"], t["tool_name"], t["rejected"], t["permission_mode"],
                    )
                    for t in parsed.tool_uses if t["tool_use_id"]
                ],
            )
        if parsed.turn_durations:
            conn.execute(
                "DELETE FROM turn_durations WHERE session_id = ?", [parsed.session_id]
            )
            conn.executemany(
                """INSERT OR REPLACE INTO turn_durations VALUES (?,?,?,?,?)""",
                [
                    (
                        td["uuid"], td["ts"], td["session_id"], td["project_path"],
                        td["duration_ms"],
                    )
                    for td in parsed.turn_durations if td["uuid"]
                ],
            )

        conn.execute(
            """INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?)""",
            [
                str(fp), parsed.session_id, mtime, size,
                dt.datetime.now(dt.timezone.utc), parsed.message_count,
            ],
        )

        stats["parsed"] += 1
        stats["messages"] += len(parsed.messages)
        stats["tool_uses"] += len(parsed.tool_uses)
        stats["turn_durations"] += len(parsed.turn_durations)

    conn.close()
    stats["seconds"] = round(time.time() - t0, 2)
    if verbose:
        print(
            f"scanned={stats['scanned']} parsed={stats['parsed']} skipped={stats['skipped']} "
            f"messages={stats['messages']} tool_uses={stats['tool_uses']} "
            f"turn_durations={stats['turn_durations']} ({stats['seconds']}s)"
        )
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.environ.get("DB_PATH", "data/usage.duckdb"))
    ap.add_argument(
        "--claude-home",
        default=os.environ.get("CLAUDE_HOME", str(Path.home() / ".claude")),
    )
    ap.add_argument("--force", action="store_true", help="re-parse all files")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    sync(
        db_path=Path(args.db),
        claude_home=Path(args.claude_home).expanduser(),
        force=args.force,
        verbose=not args.quiet,
    )


if __name__ == "__main__":
    main()
