"""Parse Claude Code JSONL transcripts."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


@dataclass
class ParsedFile:
    messages: list[dict] = field(default_factory=list)
    tool_uses: list[dict] = field(default_factory=list)
    turn_durations: list[dict] = field(default_factory=list)
    rejected_tool_use_ids: set[str] = field(default_factory=set)
    session_id: str | None = None
    project_path: str | None = None
    message_count: int = 0


def _iter_lines(path: Path) -> Iterable[dict]:
    with path.open() as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def parse_file(path: Path) -> ParsedFile:
    """Parse one JSONL session file. Streams the file once.

    Tracks current permission_mode (from user message headers) and tags each
    tool_use with the mode active at parse time.
    """
    out = ParsedFile()
    current_permission_mode: str | None = None

    for d in _iter_lines(path):
        out.message_count += 1
        t = d.get("type")
        sid = d.get("sessionId") or out.session_id
        cwd = d.get("cwd") or out.project_path
        if sid and not out.session_id:
            out.session_id = sid
        if cwd and not out.project_path:
            out.project_path = cwd

        # permission mode tracking (appears on user messages)
        if t == "user" and "permissionMode" in d:
            current_permission_mode = d.get("permissionMode")

        ts = d.get("timestamp")

        if t == "assistant":
            msg = d.get("message") or {}
            usage = msg.get("usage") or {}
            cache_creation = usage.get("cache_creation") or {}
            content = msg.get("content") or []

            has_tool_use = False
            has_thinking = False
            if isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    ct = c.get("type")
                    if ct == "tool_use":
                        has_tool_use = True
                        out.tool_uses.append(
                            {
                                "tool_use_id": c.get("id"),
                                "ts": ts,
                                "session_id": sid,
                                "project_path": cwd,
                                "message_uuid": d.get("uuid"),
                                "tool_name": c.get("name"),
                                "rejected": False,
                                "permission_mode": current_permission_mode,
                            }
                        )
                    elif ct == "thinking":
                        has_thinking = True

            out.messages.append(
                {
                    "uuid": d.get("uuid"),
                    "ts": ts,
                    "session_id": sid,
                    "project_path": cwd,
                    "model": msg.get("model"),
                    "input_tokens": usage.get("input_tokens", 0) or 0,
                    "output_tokens": usage.get("output_tokens", 0) or 0,
                    "cache_read": usage.get("cache_read_input_tokens", 0) or 0,
                    "cache_create_5m": cache_creation.get(
                        "ephemeral_5m_input_tokens", 0
                    )
                    or 0,
                    "cache_create_1h": cache_creation.get(
                        "ephemeral_1h_input_tokens", 0
                    )
                    or 0,
                    "service_tier": usage.get("service_tier"),
                    "entrypoint": d.get("entrypoint"),
                    "version": d.get("version"),
                    "git_branch": d.get("gitBranch"),
                    "has_tool_use": has_tool_use,
                    "has_thinking": has_thinking,
                }
            )

        elif t == "user":
            msg = d.get("message") or {}
            content = msg.get("content")
            if isinstance(content, list):
                for c in content:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") != "tool_result":
                        continue
                    tu_id = c.get("tool_use_id")
                    inner = c.get("content")
                    if tu_id and inner == "User rejected tool use":
                        out.rejected_tool_use_ids.add(tu_id)

        elif t == "system" and d.get("subtype") == "turn_duration":
            out.turn_durations.append(
                {
                    "uuid": d.get("uuid"),
                    "ts": ts,
                    "session_id": sid,
                    "project_path": cwd,
                    "duration_ms": d.get("durationMs", 0) or 0,
                }
            )

    # apply rejection flags
    if out.rejected_tool_use_ids:
        for tu in out.tool_uses:
            if tu["tool_use_id"] in out.rejected_tool_use_ids:
                tu["rejected"] = True

    return out
