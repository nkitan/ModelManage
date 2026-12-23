"""Fast, autofs-safe filesystem probes and scanners.

Configured workspace roots may point at an autofs mount that currently has no
mounted device (for example an unplugged external model drive).  Calling
``Path.exists()`` / ``Path.is_dir()`` / ``os.listdir()`` on such a path blocks
for several seconds inside the kernel automount helper.  These helpers consult
``/proc/self/mountinfo`` first and treat unmounted autofs subtrees as absent
without touching the filesystem.  Normal paths keep standard ``Path`` semantics.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Iterator


def _normalize(path: Path) -> Path:
    expanded = path.expanduser()
    if not expanded.is_absolute():
        expanded = Path.cwd() / expanded
    return Path(os.path.normpath(str(expanded)))


def _unescape_mountinfo(value: str) -> str:
    return (
        value.replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def _load_mounts() -> tuple[tuple[str, str], ...]:
    entries: list[tuple[str, str]] = []
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                left, sep, right = line.partition(" - ")
                if not sep:
                    continue
                fields = left.split()
                if len(fields) < 5:
                    continue
                mount_point = _unescape_mountinfo(fields[4])
                right_fields = right.split()
                fstype = right_fields[0] if right_fields else ""
                entries.append((os.path.normpath(mount_point), fstype))
    except OSError:
        return ()
    return tuple(entries)


_MOUNTS = _load_mounts()
_MOUNTS_LOADED_AT = time.monotonic()


def _mounts() -> tuple[tuple[str, str], ...]:
    """Return mountinfo entries, refreshed periodically so late mounts are seen."""
    global _MOUNTS, _MOUNTS_LOADED_AT
    now = time.monotonic()
    if now - _MOUNTS_LOADED_AT > 2.0:
        _MOUNTS = _load_mounts()
        _MOUNTS_LOADED_AT = now
    return _MOUNTS


def _is_under(path: str, mount_point: str) -> bool:
    if mount_point == "/":
        return path.startswith("/")
    return path == mount_point or path.startswith(mount_point + "/")


def is_blocked(path: Path | str) -> bool:
    """Return True when ``path`` lies in an autofs subtree with no real mount."""
    mounts = _mounts()
    if not mounts:
        return False
    try:
        raw = os.fspath(path)
    except TypeError:
        return False
    normalized = os.path.normpath(os.path.expanduser(raw))
    matched: list[tuple[int, str]] = []
    for mount_point, fstype in mounts:
        if _is_under(normalized, mount_point):
            matched.append((len(mount_point), fstype))
    if not matched:
        return False
    deepest = max(length for length, _ in matched)
    deepest_types = {fstype for length, fstype in matched if length == deepest}
    return deepest_types == {"autofs"}


def path_exists(path: Path) -> bool:
    """Like ``Path.exists()`` but avoids triggering unmounted autofs mounts."""
    return False if is_blocked(path) else path.exists()


def path_is_dir(path: Path) -> bool:
    """Like ``Path.is_dir()`` but avoids triggering unmounted autofs mounts."""
    return False if is_blocked(path) else path.is_dir()


def path_is_file(path: Path) -> bool:
    """Like ``Path.is_file()`` but avoids triggering unmounted autofs mounts."""
    return False if is_blocked(path) else path.is_file()


def path_is_symlink(path: Path) -> bool:
    """Like ``Path.is_symlink()`` without triggering unmounted autofs mounts."""
    return False if is_blocked(path) else path.is_symlink()


def path_lexists(path: Path) -> bool:
    """True for existing files and dangling symlinks, autofs-safe."""
    if is_blocked(path):
        return False
    return os.path.lexists(path)


def path_resolve(path: Path) -> Path:
    """Resolve a path, falling back to lexical normalization when blocked."""
    if is_blocked(path):
        return _normalize(path)
    return path.resolve()


def safe_stat(path: Path) -> os.stat_result:
    """``path.stat()`` that raises FileNotFoundError for blocked autofs paths."""
    if is_blocked(path):
        raise FileNotFoundError(f"Unmounted autofs path: {path}")
    return path.stat()


def safe_iterdir(path: Path) -> Iterator[Path]:
    """Iterate a directory, yielding nothing when the path is blocked/absent."""
    if not path_is_dir(path):
        return iter(())
    try:
        return iter(sorted(path.iterdir()))
    except OSError:
        return iter(())


def walk_sorted(
    root: Path,
    *,
    prune_dir_names: set[str] | None = None,
    prune_paths: set[Path] | None = None,
) -> Iterator[tuple[Path, list[str], list[str]]]:
    """os.walk-compatible sorted traversal that is autofs-safe and avoids symlink loops."""
    if not path_is_dir(root):
        return
    prune_names = prune_dir_names or set()
    prune_set = prune_paths or set()
    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(os.scandir(current), key=lambda entry: entry.name)
        except OSError:
            continue
        dirnames: list[str] = []
        filenames: list[str] = []
        descend: list[Path] = []
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in prune_names or entry.is_symlink():
                        continue
                    child = Path(entry.path)
                    if child in prune_set:
                        continue
                    dirnames.append(entry.name)
                    descend.append(child)
                else:
                    filenames.append(entry.name)
            except OSError:
                continue
        yield current, dirnames, filenames
        stack.extend(reversed(descend))
