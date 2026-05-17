from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def claude_home() -> Path:
    raw = (
        os.environ.get("CLAUDE_HOME")
        or os.environ.get("CLAUDE_CONFIG_DIR")
        or str(Path.home() / ".claude")
    )
    return Path(raw).expanduser()


def db_path() -> Path:
    raw = os.environ.get("DB_PATH") or "data/usage.duckdb"
    p = Path(raw).expanduser()
    return p if p.is_absolute() else PROJECT_ROOT / p
