"""Model symlinking (flat `all/` directory index of GGUF / model files)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_EXCLUDE_DIRS = {".git", "datasets", "dws", "ModelManage", "__pycache__", ".venv", "venv"}


@dataclass
class LinkCollision:
    """Represents a filename collision when linking into the flat target directory."""

    filename: str
    existing_target: Path
    skipped_source: Path


@dataclass
class LinkReport:
    """Summary of a model linking operation."""

    root: Path
    target_dir: Path
    dry_run: bool
    created: list[tuple[Path, Path]] = field(default_factory=list)
    already_linked: list[Path] = field(default_factory=list)
    pruned: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    collisions: list[LinkCollision] = field(default_factory=list)


def _normalize_extensions(extensions: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    out: list[str] = []
    for ext in extensions:
        cleaned = ext.strip().lower()
        if not cleaned:
            continue
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        out.append(cleaned)
    return tuple(out) or (".gguf",)


def link_models(
    root: Path,
    target_dir: Path,
    *,
    extensions: tuple[str, ...] | list[str] = (".gguf",),
    exclude_dirs: set[str] | None = None,
    rebuild: bool = False,
    prune: bool = True,
    relative: bool = False,
    dry_run: bool = False,
) -> LinkReport:
    """Scan `root` for model files and symlink them into `target_dir`."""
    resolved_root = root.expanduser().resolve()
    resolved_target = target_dir.expanduser().resolve()
    exts = _normalize_extensions(extensions)
    excludes = set(DEFAULT_EXCLUDE_DIRS)
    if exclude_dirs:
        excludes.update(exclude_dirs)

    report = LinkReport(root=resolved_root, target_dir=resolved_target, dry_run=dry_run)

    if not dry_run:
        resolved_target.mkdir(parents=True, exist_ok=True)

    # Track symlinks we plan to remove during dry-run so we can simulate rebuild/prune accurately.
    planned_removals: set[Path] = set()

    if resolved_target.is_dir():
        for entry in sorted(resolved_target.iterdir()):
            if not entry.is_symlink():
                continue
            if rebuild:
                report.removed.append(entry)
                planned_removals.add(entry)
                if not dry_run:
                    entry.unlink()
            elif prune and not entry.exists():
                report.pruned.append(entry)
                planned_removals.add(entry)
                if not dry_run:
                    entry.unlink()

    # Walk root recursively, pruning target_dir and excluded directory names.
    discovered: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(resolved_root):
        current = Path(dirpath).resolve()
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in excludes and (current / d).resolve() != resolved_target
        )
        for fname in sorted(filenames):
            if fname.lower().endswith(exts):
                full_path = current / fname
                if full_path.is_file() and not full_path.is_symlink():
                    discovered.append(full_path)

    planned_links: dict[str, Path] = {}

    for source_path in discovered:
        filename = source_path.name
        link_path = resolved_target / filename

        # Check existing link or file on disk (unless scheduled for removal)
        if link_path.is_symlink() and link_path not in planned_removals:
            try:
                existing_resolved = link_path.resolve()
            except OSError:
                existing_resolved = link_path
            if existing_resolved == source_path:
                report.already_linked.append(link_path)
            else:
                report.collisions.append(
                    LinkCollision(
                        filename=filename,
                        existing_target=existing_resolved,
                        skipped_source=source_path,
                    )
                )
            continue

        if link_path.exists() and link_path not in planned_removals:
            report.collisions.append(
                LinkCollision(
                    filename=filename,
                    existing_target=link_path,
                    skipped_source=source_path,
                )
            )
            continue

        if filename in planned_links:
            report.collisions.append(
                LinkCollision(
                    filename=filename,
                    existing_target=planned_links[filename],
                    skipped_source=source_path,
                )
            )
            continue

        planned_links[filename] = source_path
        link_target = (
            Path(os.path.relpath(source_path, start=resolved_target))
            if relative
            else source_path
        )
        report.created.append((link_path, link_target))
        if not dry_run:
            link_path.symlink_to(link_target)

    return report
