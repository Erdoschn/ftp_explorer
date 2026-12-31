"""Load a visual theme pack without coupling it to FTP or update services."""

# 模块职责：主题加载器：校验主题标识、注册/动态发现主题，并在主题不可用时回退到默认主题。
from __future__ import annotations

import importlib
import re

from .themes.minimal.theme import ThemePack as MinimalThemePack

DEFAULT_THEME = "minimal"
_THEME_ID = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
THEME_REGISTRY = {DEFAULT_THEME: MinimalThemePack}


def register_theme(theme_id: str, factory) -> None:
    """Register an optional theme implementation under a stable identifier."""
    if not isinstance(theme_id, str) or not _THEME_ID.fullmatch(theme_id):
        raise ValueError("Theme identifiers must be lowercase package-safe names.")
    THEME_REGISTRY[theme_id] = factory


def load_theme(root, theme_id: str = DEFAULT_THEME):
    """Load and apply a theme pack. Unknown or invalid IDs fall back safely."""
    if not isinstance(theme_id, str) or not _THEME_ID.fullmatch(theme_id):
        theme_id = DEFAULT_THEME
    factory = THEME_REGISTRY.get(theme_id)
    if factory is None:
        try:
            module = importlib.import_module(f"{__package__}.themes.{theme_id}.theme")
            factory = module.ThemePack
            register_theme(theme_id, factory)
        except (ImportError, AttributeError, TypeError):
            factory = THEME_REGISTRY[DEFAULT_THEME]
    theme = factory()
    theme.apply(root)
    return theme
