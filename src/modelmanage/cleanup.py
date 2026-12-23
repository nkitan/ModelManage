"""Safe, dry-run-first model library cleanup utilities."""

from __future__ import annotations

import fnmatch
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .fs import path_exists, path_is_dir, path_is_file, path_is_symlink, path_resolve, walk_sorted

PROTECTED_TOP_DIRS = {
    ".git",
    "all",
    "datasets",
    "dws",
    "ModelManage",
    "modelfiles",
    "optimum-commands",
    "temp",
    "__pycache__",
    ".venv",
    "venv",
}

PARTIAL_EXTENSIONS = (".aria2", ".part", ".tmp", ".crdownload")

WEIGHT_EXTENSIONS = {
    ".gguf",
    ".ggml",
    ".safetensors",
    ".bin",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".cact",
    ".model",
    ".mlmodel",
    ".tflite",
    ".pb",
    ".h5",
    ".msgpack",
    ".npz",
    ".npy",
    ".pkl",
}


@dataclass(frozen=True)
class CleanupItem:
    """A single candidate file, symlink, or directory for cleanup."""

    category: str  # "dangling_link" | "partial_download" | "empty_dir" | "weightless_repo"
    action: str    # "DELETE_LINK" | "DELETE_FILE" | "DELETE_DIR"
    path: Path
    size_bytes: int
    reason: str


@dataclass
class CleanupSummary:
    """Result of executing (or previewing) a cleanup plan."""

    apply: bool
    items: list[CleanupItem] = field(default_factory=list)
    executed: list[CleanupItem] = field(default_factory=list)
    errors: list[tuple[CleanupItem, str]] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(item.size_bytes for item in self.items)

    @property
    def freed_bytes(self) -> int:
        return sum(item.size_bytes for item in self.executed)


def _dir_size(path: Path) -> int:
    total = 0
    for current, _dirnames, filenames in walk_sorted(path, prune_dir_names={".git"}):
        for fname in filenames:
            fp = current / fname
            try:
                if not os.path.islink(fp):
                    total += os.lstat(fp).st_size
            except OSError:
                pass
    return total


def _is_excluded(path: Path, root: Path, exclude_patterns: list[str] | None) -> bool:
    if not exclude_patterns:
        return False
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        rel = str(path)
    for pat in exclude_patterns:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(path.name, pat):
            return True
    return False


def find_dangling_symlinks(
    search_root: Path,
    *,
    exclude_patterns: list[str] | None = None,
) -> list[CleanupItem]:
    """Find broken symlinks under `search_root`."""
    resolved = path_resolve(search_root.expanduser())
    if not path_is_dir(resolved):
        return []

    items: list[CleanupItem] = []
    for current, _dirnames, filenames in walk_sorted(resolved, prune_dir_names={".git"}):
        for name in filenames:
            candidate = current / name
            if path_is_symlink(candidate) and not path_exists(candidate):
                if _is_excluded(candidate, resolved, exclude_patterns):
                    continue
                try:
                    raw_target = os.readlink(candidate)
                except OSError:
                    raw_target = "<unreadable>"
                items.append(
                    CleanupItem(
                        category="dangling_link",
                        action="DELETE_LINK",
                        path=candidate,
                        size_bytes=0,
                        reason=f"Broken symlink pointing to missing target: {raw_target}",
                    )
                )
    return items


def find_partial_downloads(
    root: Path,
    *,
    min_age_hours: float = 0.0,
    exclude_patterns: list[str] | None = None,
) -> list[CleanupItem]:
    """Find incomplete download artifacts (*.aria2, *.part, *.tmp, *.crdownload)."""
    resolved = path_resolve(root.expanduser())
    if not path_is_dir(resolved):
        return []

    now = time.time()
    min_age_seconds = max(0.0, min_age_hours * 3600.0)
    items: list[CleanupItem] = []

    for current, _dirnames, filenames in walk_sorted(resolved):
        if current == resolved:
            rel_parts: tuple[str, ...] = ()
        else:
            try:
                rel_parts = current.relative_to(resolved).parts
            except ValueError:
                continue
        if rel_parts and rel_parts[0] in PROTECTED_TOP_DIRS:
            continue
        for fname in filenames:
            if not fname.lower().endswith(PARTIAL_EXTENSIONS):
                continue
            fpath = current / fname
            if path_is_symlink(fpath) or not path_is_file(fpath):
                continue
            if _is_excluded(fpath, resolved, exclude_patterns):
                continue
            try:
                st = fpath.stat()
            except OSError:
                continue
            age = now - st.st_mtime
            if age < min_age_seconds:
                continue
            items.append(
                CleanupItem(
                    category="partial_download",
                    action="DELETE_FILE",
                    path=fpath,
                    size_bytes=st.st_size,
                    reason=f"Partial/temporary download file ({fname})",
                )
            )
    return items


def find_empty_dirs(
    root: Path,
    *,
    exclude_patterns: list[str] | None = None,
) -> list[CleanupItem]:
    """Find empty directories under `root` (excluding protected top-level dirs)."""
    resolved = path_resolve(root.expanduser())
    if not path_is_dir(resolved):
        return []

    items: list[CleanupItem] = []
    planned_empty: set[Path] = set()

    for current, dirnames, filenames in reversed(list(walk_sorted(resolved))):
        if current == resolved:
            continue
        try:
            rel_parts = current.relative_to(resolved).parts
        except ValueError:
            continue
        if rel_parts and rel_parts[0] in PROTECTED_TOP_DIRS:
            continue
        if ".git" in rel_parts:
            continue
        if _is_excluded(current, resolved, exclude_patterns):
            continue

        remaining_dirs = [d for d in dirnames if (current / d) not in planned_empty]
        if not filenames and not remaining_dirs:
            planned_empty.add(current)
            items.append(
                CleanupItem(
                    category="empty_dir",
                    action="DELETE_DIR",
                    path=current,
                    size_bytes=0,
                    reason="Empty directory",
                )
            )
    return items


def _contains_weight_files(directory: Path) -> bool:
    for current, _dirnames, filenames in walk_sorted(directory, prune_dir_names={".git"}):
        for fname in filenames:
            lower = fname.lower()
            if any(lower.endswith(ext) for ext in WEIGHT_EXTENSIONS):
                return True
    return False


def find_weightless_repos(
    root: Path,
    *,
    exclude_patterns: list[str] | None = None,
) -> list[CleanupItem]:
    """Find `<category>/<subdir>` directories that contain files but zero model weights."""
    resolved = path_resolve(root.expanduser())
    if not path_is_dir(resolved):
        return []

    items: list[CleanupItem] = []
    for cat_dir in sorted(resolved.iterdir()):
        if not path_is_dir(cat_dir) or path_is_symlink(cat_dir):
            continue
        if cat_dir.name in PROTECTED_TOP_DIRS or cat_dir.name.startswith("."):
            continue
        for sub_dir in sorted(cat_dir.iterdir()):
            if not path_is_dir(sub_dir) or path_is_symlink(sub_dir):
                continue
            if _is_excluded(sub_dir, resolved, exclude_patterns):
                continue
            # Skip completely empty dirs (handled by find_empty_dirs)
            has_any_file = any(True for _current, _dirs, files in walk_sorted(sub_dir) if files)
            if not has_any_file:
                continue
            if not _contains_weight_files(sub_dir):
                size = _dir_size(sub_dir)
                items.append(
                    CleanupItem(
                        category="weightless_repo",
                        action="DELETE_DIR",
                        path=sub_dir,
                        size_bytes=size,
                        reason="Directory contains no model weight files (.gguf/.safetensors/.bin/.pt/.onnx/etc.)",
                    )
                )
    return items


def execute_cleanup(items: list[CleanupItem], *, apply: bool = False) -> CleanupSummary:
    """Execute or preview a list of cleanup items."""
    summary = CleanupSummary(apply=apply, items=list(items))
    if not apply:
        return summary

    for item in items:
        try:
            if item.action == "DELETE_LINK":
                if path_is_symlink(item.path):
                    item.path.unlink()
                    summary.executed.append(item)
            elif item.action == "DELETE_FILE":
                if path_is_file(item.path) and not path_is_symlink(item.path):
                    item.path.unlink()
                    summary.executed.append(item)
            elif item.action == "DELETE_DIR":
                if path_is_dir(item.path) and not path_is_symlink(item.path):
                    shutil.rmtree(item.path)
                    summary.executed.append(item)
        except OSError as exc:
            summary.errors.append((item, str(exc)))

    return summary
