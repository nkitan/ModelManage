"""Workspace inventory and disk usage statistics."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .cleanup import PROTECTED_TOP_DIRS, WEIGHT_EXTENSIONS
from .config import WorkspaceConfig
from .fs import path_exists, path_is_dir, path_is_symlink, walk_sorted
from .generator import list_dw_files, next_dw_number
from .manifest import list_t_files, next_t_number


@dataclass
class CategoryStats:
    name: str
    gguf_count: int = 0
    weight_count: int = 0
    total_files: int = 0
    total_bytes: int = 0


@dataclass
class WorkspaceStats:
    root: Path
    datasets_dir: Path | None = None
    dataset_exists: bool = False
    dataset_files: int = 0
    dataset_bytes: int = 0
    config_files: tuple[Path, ...] = ()
    categories: list[CategoryStats] = field(default_factory=list)
    total_bytes: int = 0
    total_ggufs: int = 0
    total_weights: int = 0
    valid_links: int = 0
    dangling_links: int = 0
    t_count: int = 0
    next_t: int = 1
    dw_count: int = 0
    next_dw: int = 1


def collect_stats(config: WorkspaceConfig) -> WorkspaceStats:
    """Gather disk usage, model counts, link health, and script counts."""
    stats = WorkspaceStats(
        root=config.root,
        datasets_dir=config.datasets_dir,
        config_files=config.config_files,
    )

    weight_exts = tuple(WEIGHT_EXTENSIONS)
    if path_is_dir(config.root):
        try:
            root_entries = sorted(config.root.iterdir())
        except OSError:
            root_entries = []
        for entry in root_entries:
            if not path_is_dir(entry) or path_is_symlink(entry):
                continue
            if entry.name in PROTECTED_TOP_DIRS or entry.name.startswith("."):
                continue

            cat = CategoryStats(name=entry.name)
            for current, _dirnames, filenames in walk_sorted(entry, prune_dir_names={".git"}):
                for fname in filenames:
                    fpath = current / fname
                    try:
                        if os.path.islink(fpath):
                            continue
                        st = os.lstat(fpath)
                    except OSError:
                        continue
                    cat.total_files += 1
                    lower = fname.lower()
                    if lower.endswith(".gguf"):
                        cat.gguf_count += 1
                    if lower.endswith(weight_exts):
                        cat.weight_count += 1
                    cat.total_bytes += st.st_size
            stats.categories.append(cat)
            stats.total_bytes += cat.total_bytes
            stats.total_ggufs += cat.gguf_count
            stats.total_weights += cat.weight_count

    stats.categories.sort(key=lambda c: c.total_bytes, reverse=True)

    if path_is_dir(config.datasets_dir):
        stats.dataset_exists = True
        for current, _dirnames, filenames in walk_sorted(config.datasets_dir, prune_dir_names={".git"}):
            for fname in filenames:
                fpath = current / fname
                try:
                    if os.path.islink(fpath):
                        continue
                    stats.dataset_bytes += os.lstat(fpath).st_size
                    stats.dataset_files += 1
                except OSError:
                    pass

    if path_is_dir(config.all_dir):
        try:
            all_entries = sorted(config.all_dir.iterdir())
        except OSError:
            all_entries = []
        for item in all_entries:
            if path_is_symlink(item):
                if path_exists(item):
                    stats.valid_links += 1
                else:
                    stats.dangling_links += 1

    stats.t_count = len(list_t_files(config.ts_dir))
    stats.next_t = next_t_number(config.ts_dir)
    stats.dw_count = len(list_dw_files(config.dws_dir))
    stats.next_dw = next_dw_number(config.dws_dir, config.root)

    return stats
