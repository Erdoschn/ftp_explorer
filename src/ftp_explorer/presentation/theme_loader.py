"""Load a visual theme pack without coupling it to FTP or update services."""
from __future__ import annotations

import importlib
import re

DEFAULT_THEME = "minimal"
_THEME_ID = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")


def load_theme(root, theme_id: str = DEFAULT_THEME):
    """Load and apply a theme pack. Unknown or invalid IDs fall back safely."""
    if not isinstance(theme_id, str) or not _THEME_ID.fullmatch(theme_id):
        theme_id = DEFAULT_THEME
    try:
        module = importlib.import_module(
            f"{__package__}.themes.{theme_id}.theme"
        )
        theme = module.ThemePack()
    except (ImportError, AttributeError, TypeError):
        module = importlib.import_module(
            f"{__package__}.themes.{DEFAULT_THEME}.theme"
        )
        theme = module.ThemePack()
    theme.apply(root)
    return theme
