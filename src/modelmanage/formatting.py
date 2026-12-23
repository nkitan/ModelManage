"""Terminal formatting utilities (ANSI colors, tables, human-readable sizes)."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from typing import Sequence


def use_color(stream=None) -> bool:
    """Return True if ANSI colors should be emitted on stream."""
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    target = stream or sys.stdout
    return hasattr(target, "isatty") and target.isatty()


class Style:
    """Lightweight ANSI color helper."""

    _forced_disabled: bool = False

    @classmethod
    def set_enabled(cls, enabled: bool) -> None:
        cls._forced_disabled = not enabled

    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    CYAN = "\033[36m"

    @classmethod
    def wrap(cls, text: str, *codes: str, enabled: bool | None = None) -> str:
        if cls._forced_disabled:
            return text
        if enabled is None:
            enabled = use_color()
        if not enabled or not codes:
            return text
        return f"{''.join(codes)}{text}{cls.RESET}"

    @classmethod
    def bold(cls, text: str) -> str:
        return cls.wrap(text, cls.BOLD)

    @classmethod
    def dim(cls, text: str) -> str:
        return cls.wrap(text, cls.DIM)

    @classmethod
    def green(cls, text: str) -> str:
        return cls.wrap(text, cls.GREEN)

    @classmethod
    def yellow(cls, text: str) -> str:
        return cls.wrap(text, cls.YELLOW)

    @classmethod
    def red(cls, text: str) -> str:
        return cls.wrap(text, cls.RED)

    @classmethod
    def cyan(cls, text: str) -> str:
        return cls.wrap(text, cls.CYAN)


def format_bytes(num_bytes: int | float) -> str:
    """Format byte counts into human-readable units."""
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(value) < 1024.0 or unit == "PB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{value:.2f} PB"


def format_timestamp(epoch: float) -> str:
    """Format a POSIX timestamp in local time."""
    dt = datetime.fromtimestamp(epoch, tz=timezone.utc).astimezone()
    return dt.strftime("%Y-%m-%d %H:%M")


def format_duration(seconds: float) -> str:
    """Format a duration in seconds into a compact string like 2h 14m."""
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h"
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    right_align: set[int] | None = None,
) -> str:
    """Render a clean, aligned plain-text table."""
    right_align = right_align or set()
    str_rows = [[str(cell) for cell in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in str_rows:
        for i, cell in enumerate(row):
            # Rows wider than the header list extend the column set instead
            # of indexing past `widths` in fmt_row below.
            while i >= len(widths):
                widths.append(0)
            widths[i] = max(widths[i], len(cell))

    def fmt_row(cells: Sequence[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            w = widths[i]
            if i in right_align:
                parts.append(cell.rjust(w))
            else:
                parts.append(cell.ljust(w))
        return "  ".join(parts).rstrip()

    lines = [
        Style.bold(fmt_row(headers)),
        Style.dim("  ".join("-" * w for w in widths)),
    ]
    for row in str_rows:
        lines.append(fmt_row(row))
    return "\n".join(lines)
