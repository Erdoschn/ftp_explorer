"""Remote file date parsing and stable Modified-column sorting."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Iterable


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
            # Unix LIST omits the year. If the inferred date is in the future,
            # it most likely belongs to the previous year.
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


def sort_entries(entries: Iterable[dict], newest_first: bool = True) -> list[dict]:
    """Sort known dates and keep entries with unknown dates at the end."""
    known: list[tuple[float, int, dict]] = []
    unknown: list[tuple[int, dict]] = []
    for index, item in enumerate(entries):
        timestamp = parse_modified(item.get("modified", ""))
        if timestamp is None:
            unknown.append((index, item))
        else:
            known.append((timestamp, index, item))
    known.sort(key=lambda row: row[0], reverse=newest_first)
    return [row[2] for row in known] + [row[1] for row in unknown]
