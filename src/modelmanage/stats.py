"""Workspace inventory and disk usage statistics."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .cleanup import PROTECTED_TOP_DIRS, WEIGHT_EXTENSIONS
from .config import WorkspaceConfig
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

    if config.root.is_dir():
        for entry in sorted(config.root.iterdir()):
            if not entry.is_dir() or entry.is_symlink():
                continue
            if entry.name in PROTECTED_TOP_DIRS or entry.name.startswith("."):
                continue

            cat = CategoryStats(name=entry.name)
            for dirpath, dirnames, filenames in os.walk(entry):
                dirnames[:] = [d for d in dirnames if d != ".git"]
                for fname in filenames:
                    fpath = Path(dirpath) / fname
                    if fpath.is_symlink():
                        continue
                    cat.total_files += 1
                    lower = fname.lower()
                    if lower.endswith(".gguf"):
                        cat.gguf_count += 1
                    if any(lower.endswith(ext) for ext in WEIGHT_EXTENSIONS):
                        cat.weight_count += 1
                    try:
                        cat.total_bytes += fpath.stat().st_size
                    except OSError:
                        pass
            stats.categories.append(cat)
            stats.total_bytes += cat.total_bytes
            stats.total_ggufs += cat.gguf_count
            stats.total_weights += cat.weight_count

    stats.categories.sort(key=lambda c: c.total_bytes, reverse=True)

    if config.datasets_dir.is_dir():
        stats.dataset_exists = True
        for dirpath, dirnames, filenames in os.walk(config.datasets_dir):
            dirnames[:] = [d for d in dirnames if d != ".git"]
            for fname in filenames:
                fpath = Path(dirpath) / fname
                if fpath.is_symlink():
                    continue
                stats.dataset_files += 1
                try:
                    stats.dataset_bytes += fpath.stat().st_size
                except OSError:
                    pass

    if config.all_dir.is_dir():
        for item in config.all_dir.iterdir():
            if item.is_symlink():
                if item.exists():
                    stats.valid_links += 1
                else:
                    stats.dangling_links += 1

    stats.t_count = len(list_t_files(config.ts_dir))
    stats.next_t = next_t_number(config.ts_dir)
    stats.dw_count = len(list_dw_files(config.dws_dir))
    stats.next_dw = next_dw_number(config.dws_dir, config.root)

    return stats
