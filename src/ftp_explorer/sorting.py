"""Sorting helpers for remote directory listings."""

# 模块职责：排序工具：把服务器返回的文件元数据转换为可比较值，并按用户选择的列和方向排序。

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterable


# 职责说明：将服务器时间文本转换为可排序的时间值。
def parse_modified(value: object) -> float | None:
    """Return a sortable timestamp, or None when the server date is unknown.

    MLSD modify facts are UTC timestamps. LIST output is server-local and often
    omits the year, so its timestamp is necessarily an approximation.
    """
    if not value:
        return None
    text = str(value).strip()

    match = re.fullmatch(r"(\d{14})(?:\.\d+)?", text)
    if match:
        try:
            parsed = datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            return parsed.timestamp()
        except ValueError:
            return None

    now = datetime.now()
    for fmt in ("%b %d %H:%M", "%b  %d %H:%M"):
        try:
            parsed = datetime.strptime(f"{text} {now.year}", fmt + " %Y")
            if parsed > now:
                parsed = parsed.replace(year=now.year - 1)
            return parsed.timestamp()
        except ValueError:
            continue
    for fmt in ("%b %d %Y", "%b  %d %Y", "%m-%d-%Y %I:%M%p", "%m-%d-%y %I:%M%p"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except (ValueError, OverflowError):
        return None


# 职责说明：把文件大小文本转换为可比较的数值。
def parse_size(value: object) -> float | None:
    """Parse a byte count or a human-readable size; return None if unavailable."""
    if value is None or str(value).strip() == "":
        return None
    match = re.fullmatch(
        r"\s*([0-9][0-9,]*(?:\.\d+)?)\s*(B|KB|KIB|MB|MIB|GB|GIB|TB|TIB)?\s*",
        str(value),
        re.IGNORECASE,
    )
    if not match:
        return None
    amount = float(match.group(1).replace(",", ""))
    unit = (match.group(2) or "B").upper()
    power = {"B": 0, "KB": 1, "KIB": 1, "MB": 2, "MIB": 2,
             "GB": 3, "GIB": 3, "TB": 4, "TIB": 4}[unit]
    return amount * (1024 ** power)


# 职责说明：按指定字段和方向对目录条目排序。
def sort_entries_by(entries: Iterable[dict], column: str, ascending: bool = True) -> list[dict]:
    """Sort by a visible file-list column; unavailable values always stay last."""
    if column not in {"name", "type", "size", "modified"}:
        raise ValueError(f"Unsupported sort column: {column}")

    known: list[tuple[object, int, dict]] = []
    unknown: list[tuple[int, dict]] = []
    for index, item in enumerate(entries):
        raw = item.get(column, "")
        if column == "modified":
            key = parse_modified(raw)
        elif column == "size":
            key = parse_size(raw)
        else:
            key = str(raw or "").casefold().strip() or None
        if key is None:
            unknown.append((index, item))
        else:
            known.append((key, index, item))

    known.sort(key=lambda row: row[0], reverse=not ascending)
    return [row[2] for row in known] + [row[1] for row in unknown]


# 职责说明：提供默认排序入口并复用统一排序实现。
def sort_entries(entries: Iterable[dict], newest_first: bool = True) -> list[dict]:
    """Backward-compatible Modified-column sorting helper."""
    return sort_entries_by(entries, "modified", ascending=not newest_first)
