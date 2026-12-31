"""User preferences shared by presentation and application services.

This module deliberately has no Tkinter or FTP dependencies.
"""

# 模块职责：本地设置层：负责设置文件路径、读取、合并保存和原子替换，不依赖界面或 FTP。
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / "FTPExplorer"
SETTINGS = ROOT / "settings.json"


def load_preferences() -> dict[str, Any]:
    """Load local settings, returning an empty mapping for missing or invalid data."""
    try:
        value = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_preferences(values: dict[str, Any]) -> None:
    """Merge settings and atomically replace the on-disk JSON file."""
    ROOT.mkdir(parents=True, exist_ok=True)
    current = load_preferences()
    current.update(values)
    temporary = SETTINGS.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, indent=2), encoding="utf-8")
    os.replace(temporary, SETTINGS)


def passive_mode_enabled() -> bool:
    """Return the persisted transfer mode; passive mode is the safe default."""
    return bool(load_preferences().get("passive_mode", True))


def save_passive_mode(enabled: bool) -> None:
    """Persist the FTP data-connection mode."""
    save_preferences({"passive_mode": bool(enabled)})


def developer_mode_enabled() -> bool:
    """Return whether diagnostic connection logs should be visible."""
    return bool(load_preferences().get("developer_mode", False))


def save_developer_mode(enabled: bool) -> None:
    """Persist the developer-mode preference."""
    save_preferences({"developer_mode": bool(enabled)})


def save_update_snooze() -> None:
    """Suppress automatic update reminders for seven days."""
    save_preferences({"update_snoozed_until": int(time.time()) + 7 * 86400})
