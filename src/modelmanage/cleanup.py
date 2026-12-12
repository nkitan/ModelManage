"""Safe, dry-run-first model library cleanup utilities."""

from __future__ import annotations

import fnmatch
import os
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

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
    for dirpath, _, filenames in os.walk(path):
        for fname in filenames:
            fp = Path(dirpath) / fname
            try:
                if not fp.is_symlink():
                    total += fp.stat().st_size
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
    resolved = search_root.expanduser().resolve()
    if not resolved.is_dir():
        return []

    items: list[CleanupItem] = []
    for dirpath, dirnames, filenames in os.walk(resolved):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        current = Path(dirpath)
        for name in sorted(filenames) + sorted(dirnames):
            candidate = current / name
            if candidate.is_symlink() and not candidate.exists():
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
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        return []

    now = time.time()
    min_age_seconds = max(0.0, min_age_hours * 3600.0)
    items: list[CleanupItem] = []

    for dirpath, dirnames, filenames in os.walk(resolved):
        current = Path(dirpath)
        if current == resolved:
            dirnames[:] = sorted(d for d in dirnames if d not in PROTECTED_TOP_DIRS)
        else:
            dirnames[:] = sorted(d for d in dirnames if d != ".git")

        for fname in sorted(filenames):
            if not fname.lower().endswith(PARTIAL_EXTENSIONS):
                continue
            fpath = current / fname
            if fpath.is_symlink() or not fpath.is_file():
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
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        return []

    items: list[CleanupItem] = []
    planned_empty: set[Path] = set()

    for dirpath, dirnames, filenames in os.walk(resolved, topdown=False):
        current = Path(dirpath)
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
    for dirpath, dirnames, filenames in os.walk(directory):
        dirnames[:] = [d for d in dirnames if d != ".git"]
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
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        return []

    items: list[CleanupItem] = []
    for cat_dir in sorted(resolved.iterdir()):
        if not cat_dir.is_dir() or cat_dir.is_symlink():
            continue
        if cat_dir.name in PROTECTED_TOP_DIRS or cat_dir.name.startswith("."):
            continue
        for sub_dir in sorted(cat_dir.iterdir()):
            if not sub_dir.is_dir() or sub_dir.is_symlink():
                continue
            if _is_excluded(sub_dir, resolved, exclude_patterns):
                continue
            # Skip completely empty dirs (handled by find_empty_dirs)
            has_any_file = any(True for _, _, files in os.walk(sub_dir) if files)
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
                if item.path.is_symlink():
                    item.path.unlink()
                    summary.executed.append(item)
            elif item.action == "DELETE_FILE":
                if item.path.is_file() and not item.path.is_symlink():
                    item.path.unlink()
                    summary.executed.append(item)
            elif item.action == "DELETE_DIR":
                if item.path.is_dir() and not item.path.is_symlink():
                    shutil.rmtree(item.path)
                    summary.executed.append(item)
        except OSError as exc:
            summary.errors.append((item, str(exc)))

    return summary
