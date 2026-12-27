"""User preferences shared by presentation and application services.

This module deliberately has no Tkinter or FTP dependencies.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

ROOT = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".local" / "share")) / "FTPExplorer"
SETTINGS = ROOT / "settings.json"


def load_preferences() -> dict[str, Any]:
    try:
        value = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def save_preferences(values: dict[str, Any]) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    current = load_preferences()
    current.update(values)
    temporary = SETTINGS.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, indent=2), encoding="utf-8")
    os.replace(temporary, SETTINGS)


def passive_mode_enabled() -> bool:
    return bool(load_preferences().get("passive_mode", True))


def save_passive_mode(enabled: bool) -> None:
    save_preferences({"passive_mode": bool(enabled)})


def developer_mode_enabled() -> bool:
    return bool(load_preferences().get("developer_mode", False))


def save_developer_mode(enabled: bool) -> None:
    save_preferences({"developer_mode": bool(enabled)})


def save_update_snooze() -> None:
    save_preferences({"update_snoozed_until": int(time.time()) + 7 * 86400})
