"""Model library inventory: ls, find, disk usage (du), safe rm, and safe mv."""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .cleanup import PROTECTED_TOP_DIRS, WEIGHT_EXTENSIONS
from .config import WorkspaceConfig, normalize_path

_SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([KMGTPE]?i?B?)?\s*$", re.IGNORECASE)

_SIZE_MULTIPLIERS: dict[str, int] = {
    "": 1,
    "b": 1,
    "k": 1024,
    "kb": 1024,
    "kib": 1024,
    "m": 1024**2,
    "mb": 1024**2,
    "mib": 1024**2,
    "g": 1024**3,
    "gb": 1024**3,
    "gib": 1024**3,
    "t": 1024**4,
    "tb": 1024**4,
    "tib": 1024**4,
    "p": 1024**5,
    "pb": 1024**5,
    "pib": 1024**5,
}

# Common quantization tags in GGUF / safetensors filenames.
_QUANT_RE = re.compile(
    r"(?:^|[-_.\s])("
    r"(?:UD-)?(?:IQ[1-4]_(?:XXS|XS|S|M|NL|BN)"
    r"|Q[2-8]_(?:K_(?:XL|L|M|S|XS)|K|0|1)"
    r"|TQ[1-2]_0"
    r"|MXFP4(?:_MOE)?"
    r"|BF16|FP16|F16|FP32|F32|FP8(?:_E4M3|_E5M2)?|INT4|INT8|AWQ|GPTQ|EXL2)"
    r")(?:[-_.\s]|$)",
    re.IGNORECASE,
)


def parse_size(spec: str) -> int:
    """Parse a human-readable size like '500M', '10G', '1.5TB' into bytes."""
    match = _SIZE_RE.match(spec)
    if not match:
        raise ValueError(f"Invalid size specification: {spec!r} (expected e.g. 500M, 10G, 1.5T)")
    amount = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit not in _SIZE_MULTIPLIERS:
        raise ValueError(f"Unknown size unit in {spec!r}")
    return int(amount * _SIZE_MULTIPLIERS[unit])


def detect_quant_tag(name: str) -> str:
    """Extract a quantization / precision tag from a model filename, if present."""
    stem = Path(name).stem
    match = _QUANT_RE.search(stem)
    if not match:
        return "-"
    return match.group(1).upper()


def _normalize_extensions(extensions: Iterable[str] | None) -> tuple[str, ...]:
    if extensions is None:
        return tuple(sorted(WEIGHT_EXTENSIONS))
    out: list[str] = []
    for raw in extensions:
        cleaned = raw.strip().lower()
        if not cleaned:
            continue
        if cleaned == "all":
            return ()
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        out.append(cleaned)
    return tuple(dict.fromkeys(out))


@dataclass(frozen=True)
class ModelEntry:
    """A single model weight (or dataset) file discovered in the workspace."""

    category: str
    rel_path: str
    path: Path
    size_bytes: int
    mtime: float
    ext: str
    quant: str
    is_dataset: bool = False


@dataclass(frozen=True)
class ModelDirEntry:
    """A model directory/repository aggregated with total size and weight counts."""

    category: str
    rel_path: str
    path: Path
    total_bytes: int
    weight_files: int
    gguf_files: int
    total_files: int
    latest_mtime: float


@dataclass(frozen=True)
class DiskMountUsage:
    """Filesystem capacity summary for a workspace directory."""

    label: str
    path: Path
    total_bytes: int
    used_bytes: int
    free_bytes: int


@dataclass
class DiskUsageReport:
    """Combined mount capacity and largest items report."""

    mounts: list[DiskMountUsage] = field(default_factory=list)
    dir_items: list[ModelDirEntry] = field(default_factory=list)
    file_items: list[ModelEntry] = field(default_factory=list)
    total_scanned_bytes: int = 0


def discover_category_roots(
    config: WorkspaceConfig,
    *,
    category: str | None = None,
    include_datasets: bool = False,
) -> list[tuple[str, Path, bool]]:
    """Return ``(category_name, directory_path, is_dataset)`` pairs to scan."""
    entries: list[tuple[str, Path, bool]] = []
    seen_paths: set[Path] = set()
    all_resolved = normalize_path(config.all_dir)

    # 1. Explicit [categories] overrides from mm.conf first (authoritative name)
    for cat_name, cat_path in sorted(config.category_dirs.items()):
        resolved = normalize_path(cat_path)
        if resolved == all_resolved or resolved in seen_paths or not resolved.is_dir():
            continue
        seen_paths.add(resolved)
        entries.append((cat_name, resolved, False))

    # 2. Top-level directories in config.root
    root_resolved = normalize_path(config.root)
    if config.root.is_dir():
        for child in sorted(config.root.iterdir()):
            if not child.is_dir() or child.is_symlink():
                continue
            if child.name in PROTECTED_TOP_DIRS or child.name.startswith("."):
                continue
            resolved = normalize_path(child)
            if resolved == all_resolved or resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            entries.append((child.name, resolved, False))

    # 2b. Additional model store roots (`model_store_paths` in mm.conf)
    scanned_roots = {root_resolved}
    for store_path in config.model_store_paths:
        store = normalize_path(store_path)
        if store in scanned_roots or store == all_resolved:
            continue
        if any(store == seen or seen in store.parents for seen in seen_paths):
            continue
        if not store.is_dir():
            continue
        scanned_roots.add(store)
        try:
            store_children = sorted(store.iterdir())
        except OSError:
            continue

        # A flat store with weight files (or valid weight symlinks) directly
        # inside becomes one category. `Path.is_file()` follows symlinks.
        has_direct_weights = any(
            f.suffix.lower() in WEIGHT_EXTENSIONS and f.is_file()
            for f in store_children
        )
        if has_direct_weights:
            if store not in seen_paths:
                seen_paths.add(store)
                entries.append((store.name, store, False))
            continue

        # Otherwise treat each top-level child directory as a category.
        for child in store_children:
            if not child.is_dir() or child.is_symlink():
                continue
            if child.name in PROTECTED_TOP_DIRS or child.name.startswith("."):
                continue
            resolved = normalize_path(child)
            if resolved == all_resolved or resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            entries.append((child.name, resolved, False))

    # 3. Datasets directory (optional or explicitly requested)
    if include_datasets or (category is not None and category.lower() == "datasets"):
        ds_resolved = normalize_path(config.datasets_dir)
        if ds_resolved.is_dir() and ds_resolved not in seen_paths:
            seen_paths.add(ds_resolved)
            entries.append(("datasets", ds_resolved, True))

    if category is not None:
        target = category.strip().strip("/").lower()
        entries = [e for e in entries if e[0].lower() == target]

    return entries


def scan_models(
    config: WorkspaceConfig,
    *,
    category: str | None = None,
    extensions: Iterable[str] | None = None,
    include_datasets: bool = False,
    min_size: int | None = None,
    max_size: int | None = None,
    sort_by: str = "name",
    reverse: bool = False,
) -> list[ModelEntry]:
    """Scan the workspace for model weight files (and optionally datasets)."""
    exts = _normalize_extensions(extensions)
    all_resolved = normalize_path(config.all_dir)
    flat_stores = {normalize_path(p) for p in config.model_store_paths}
    results: list[ModelEntry] = []

    for cat_name, cat_dir, is_dataset in discover_category_roots(
        config,
        category=category,
        include_datasets=include_datasets,
    ):
        cat_dir_resolved = normalize_path(cat_dir)
        # A flat model store such as /mnt/localllms/all often contains only
        # symlinked weights; allow those top-level links without indexing
        # symlinks (e.g. dedupe links) inside normal category trees.
        is_flat_store = cat_dir_resolved in flat_stores
        for dirpath, dirnames, filenames in os.walk(cat_dir):
            current = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if d != ".git"
                and d != "__pycache__"
                and normalize_path(current / d) != all_resolved
            )
            for fname in sorted(filenames):
                fpath = current / fname
                if fpath.is_symlink():
                    if not (is_flat_store and current == cat_dir and fpath.is_file()):
                        continue
                lower = fname.lower()
                if not is_dataset and exts and not lower.endswith(exts):
                    continue
                if is_dataset and extensions is not None and exts and not lower.endswith(exts):
                    continue
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                if min_size is not None and st.st_size < min_size:
                    continue
                if max_size is not None and st.st_size > max_size:
                    continue
                rel = str(fpath.relative_to(cat_dir))
                ext = fpath.suffix.lower() or "-"
                results.append(
                    ModelEntry(
                        category=cat_name,
                        rel_path=rel,
                        path=fpath,
                        size_bytes=st.st_size,
                        mtime=st.st_mtime,
                        ext=ext,
                        quant=detect_quant_tag(fname) if not is_dataset else "-",
                        is_dataset=is_dataset,
                    )
                )

    return _sort_model_entries(results, sort_by=sort_by, reverse=reverse)


def _sort_model_entries(
    entries: list[ModelEntry],
    *,
    sort_by: str,
    reverse: bool,
) -> list[ModelEntry]:
    if sort_by == "size":
        entries.sort(key=lambda e: (e.size_bytes, e.category, e.rel_path.lower()), reverse=not reverse)
    elif sort_by == "mtime":
        entries.sort(key=lambda e: (e.mtime, e.rel_path.lower()), reverse=not reverse)
    elif sort_by == "category":
        entries.sort(key=lambda e: (e.category.lower(), e.rel_path.lower()), reverse=reverse)
    elif sort_by == "name":
        entries.sort(key=lambda e: (e.path.name.lower(), e.category.lower(), e.rel_path.lower()), reverse=reverse)
    else:
        raise ValueError(f"Unsupported sort key: {sort_by!r}")
    return entries


def scan_model_dirs(
    config: WorkspaceConfig,
    *,
    category: str | None = None,
    include_datasets: bool = False,
    min_size: int | None = None,
    sort_by: str = "size",
    reverse: bool = False,
) -> list[ModelDirEntry]:
    """Aggregate disk usage and weight counts per top-level model directory in each category."""
    all_resolved = normalize_path(config.all_dir)
    flat_stores = {normalize_path(p) for p in config.model_store_paths}
    results: list[ModelDirEntry] = []

    for cat_name, cat_dir, _is_dataset in discover_category_roots(
        config,
        category=category,
        include_datasets=include_datasets,
    ):
        is_flat_store = normalize_path(cat_dir) in flat_stores
        try:
            children = sorted(cat_dir.iterdir())
        except OSError:
            continue

        loose_bytes = 0
        loose_weights = 0
        loose_ggufs = 0
        loose_files = 0
        loose_mtime = 0.0

        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_symlink() and not (is_flat_store and child.is_file()):
                continue
            if child.is_file():
                try:
                    st = child.stat()
                except OSError:
                    continue
                loose_bytes += st.st_size
                loose_files += 1
                loose_mtime = max(loose_mtime, st.st_mtime)
                lower = child.name.lower()
                if lower.endswith(".gguf"):
                    loose_ggufs += 1
                if any(lower.endswith(ext) for ext in WEIGHT_EXTENSIONS):
                    loose_weights += 1
                continue

            if not child.is_dir():
                continue
            if normalize_path(child) == all_resolved:
                continue

            total_bytes = 0
            weight_files = 0
            gguf_files = 0
            total_files = 0
            latest_mtime = 0.0
            try:
                latest_mtime = child.stat().st_mtime
            except OSError:
                pass

            for dirpath, dirnames, filenames in os.walk(child):
                dirnames[:] = [d for d in dirnames if d != ".git" and d != "__pycache__"]
                for fname in filenames:
                    fpath = Path(dirpath) / fname
                    if fpath.is_symlink():
                        continue
                    try:
                        st = fpath.stat()
                    except OSError:
                        continue
                    total_bytes += st.st_size
                    total_files += 1
                    latest_mtime = max(latest_mtime, st.st_mtime)
                    lower = fname.lower()
                    if lower.endswith(".gguf"):
                        gguf_files += 1
                    if any(lower.endswith(ext) for ext in WEIGHT_EXTENSIONS):
                        weight_files += 1

            if min_size is not None and total_bytes < min_size:
                continue
            results.append(
                ModelDirEntry(
                    category=cat_name,
                    rel_path=child.name,
                    path=child,
                    total_bytes=total_bytes,
                    weight_files=weight_files,
                    gguf_files=gguf_files,
                    total_files=total_files,
                    latest_mtime=latest_mtime,
                )
            )

        if loose_files > 0 and (min_size is None or loose_bytes >= min_size):
            results.append(
                ModelDirEntry(
                    category=cat_name,
                    rel_path="(top-level files)",
                    path=cat_dir,
                    total_bytes=loose_bytes,
                    weight_files=loose_weights,
                    gguf_files=loose_ggufs,
                    total_files=loose_files,
                    latest_mtime=loose_mtime,
                )
            )

    if sort_by == "size":
        results.sort(key=lambda e: (e.total_bytes, e.category, e.rel_path.lower()), reverse=not reverse)
    elif sort_by == "mtime":
        results.sort(key=lambda e: (e.latest_mtime, e.rel_path.lower()), reverse=not reverse)
    elif sort_by == "category":
        results.sort(key=lambda e: (e.category.lower(), e.rel_path.lower()), reverse=reverse)
    elif sort_by == "name":
        results.sort(key=lambda e: (e.rel_path.lower(), e.category.lower()), reverse=reverse)
    else:
        raise ValueError(f"Unsupported sort key: {sort_by!r}")

    return results


def _matches_query(text: str, query: str) -> bool:
    q = query.lower()
    t = text.lower()
    if any(ch in q for ch in ("*", "?", "[")):
        return fnmatch.fnmatch(t, q) or fnmatch.fnmatch(Path(t).name, q)
    return q in t


def find_models(
    config: WorkspaceConfig,
    query: str,
    *,
    category: str | None = None,
    extensions: Iterable[str] | None = None,
    include_datasets: bool = False,
    sort_by: str = "name",
    reverse: bool = False,
) -> list[ModelEntry]:
    """Find models whose category/relative path or filename matches ``query``."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Search query cannot be empty")
    entries = scan_models(
        config,
        category=category,
        extensions=extensions,
        include_datasets=include_datasets,
        sort_by=sort_by,
        reverse=reverse,
    )
    return [
        entry
        for entry in entries
        if _matches_query(f"{entry.category}/{entry.rel_path}", cleaned)
        or _matches_query(entry.path.name, cleaned)
    ]


def collect_disk_usage(
    config: WorkspaceConfig,
    *,
    category: str | None = None,
    include_datasets: bool = False,
    files_mode: bool = False,
    top: int = 20,
) -> DiskUsageReport:
    """Collect mount free/used space and top largest model dirs or files."""
    report = DiskUsageReport()
    seen_devs: set[int] = set()

    for label, target in (("models", config.root), ("datasets", config.datasets_dir)):
        probe = target
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        if not probe.exists():
            continue
        try:
            dev = probe.stat().st_dev
            if dev in seen_devs:
                continue
            seen_devs.add(dev)
            usage = shutil.disk_usage(probe)
        except OSError:
            continue
        report.mounts.append(
            DiskMountUsage(
                label=label,
                path=target,
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
            )
        )

    if files_mode:
        all_files = scan_models(
            config,
            category=category,
            include_datasets=include_datasets,
            sort_by="size",
        )
        report.total_scanned_bytes = sum(f.size_bytes for f in all_files)
        report.file_items = all_files[:top] if top > 0 else all_files
    else:
        all_dirs = scan_model_dirs(
            config,
            category=category,
            include_datasets=include_datasets,
            sort_by="size",
        )
        report.total_scanned_bytes = sum(d.total_bytes for d in all_dirs)
        report.dir_items = all_dirs[:top] if top > 0 else all_dirs

    return report


def resolve_model_target(config: WorkspaceConfig, ref: str) -> Path:
    """Resolve a path or workspace model name/query to a single existing Path."""
    cleaned = ref.strip()
    if not cleaned:
        raise ValueError("Target reference cannot be empty")

    # 1. Direct filesystem path (absolute or relative to CWD)
    direct = Path(cleaned).expanduser()
    if direct.exists() or direct.is_symlink():
        return direct.resolve() if direct.exists() else direct

    # 2. Relative to workspace root
    rel_root = config.root / cleaned
    if rel_root.exists() or rel_root.is_symlink():
        return rel_root.resolve() if rel_root.exists() else rel_root

    # 3. Symlink in all_dir
    in_all = config.all_dir / cleaned
    if in_all.exists():
        return in_all.resolve()

    # 4. Exact filename or category/rel_path match across workspace models & dirs
    models = scan_models(config, include_datasets=True)
    exact_models = [
        m
        for m in models
        if m.path.name.lower() == cleaned.lower()
        or f"{m.category}/{m.rel_path}".lower() == cleaned.lower()
    ]
    if len(exact_models) == 1:
        return exact_models[0].path
    if len(exact_models) > 1:
        sample = ", ".join(f"{m.category}/{m.rel_path}" for m in exact_models[:5])
        raise ValueError(f"Ambiguous model reference {ref!r}; matches: {sample}")

    dirs = scan_model_dirs(config, include_datasets=True)
    exact_dirs = [
        d
        for d in dirs
        if d.rel_path != "(top-level files)"
        and (
            d.rel_path.lower() == cleaned.lower()
            or f"{d.category}/{d.rel_path}".lower() == cleaned.lower()
        )
    ]
    if len(exact_dirs) == 1:
        return exact_dirs[0].path
    if len(exact_dirs) > 1:
        sample = ", ".join(f"{d.category}/{d.rel_path}" for d in exact_dirs[:5])
        raise ValueError(f"Ambiguous directory reference {ref!r}; matches: {sample}")

    # 5. Substring match across models
    fuzzy = [
        m
        for m in models
        if _matches_query(f"{m.category}/{m.rel_path}", cleaned)
        or _matches_query(m.path.name, cleaned)
    ]
    if len(fuzzy) == 1:
        return fuzzy[0].path
    if len(fuzzy) > 1:
        sample = ", ".join(f"{m.category}/{m.rel_path}" for m in fuzzy[:5])
        more = f" (+{len(fuzzy) - 5} more)" if len(fuzzy) > 5 else ""
        raise ValueError(f"Ambiguous model reference {ref!r}; matches: {sample}{more}")

    raise FileNotFoundError(f"Model not found: {ref!r}")


def _protected_paths(config: WorkspaceConfig) -> set[Path]:
    protected: set[Path] = {
        Path("/").resolve(),
        Path.home().resolve(),
        normalize_path(config.root),
        normalize_path(config.dws_dir),
        normalize_path(config.ts_dir),
        normalize_path(config.all_dir),
        normalize_path(config.datasets_dir),
    }
    for cat_path in config.category_dirs.values():
        protected.add(normalize_path(cat_path))
    for name in PROTECTED_TOP_DIRS:
        protected.add(normalize_path(config.root / name))
    return protected


def _path_size(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        try:
            return path.lstat().st_size if path.is_symlink() else path.stat().st_size
        except OSError:
            return 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fname in filenames:
            fp = Path(dirpath) / fname
            if fp.is_symlink():
                continue
            try:
                total += fp.stat().st_size
            except OSError:
                pass
    return total


def _find_affected_all_links(config: WorkspaceConfig, target: Path) -> list[Path]:
    """Return symlinks inside ``config.all_dir`` that point to ``target`` or inside it."""
    if not config.all_dir.is_dir():
        return []
    resolved_target = target.resolve()
    affected: list[Path] = []
    for entry in sorted(config.all_dir.iterdir()):
        if not entry.is_symlink():
            continue
        try:
            link_target = entry.resolve()
        except OSError:
            continue
        if link_target == resolved_target or resolved_target in link_target.parents:
            affected.append(entry)
    return affected


@dataclass(frozen=True)
class RemoveTarget:
    path: Path
    is_dir: bool
    size_bytes: int
    affected_links: tuple[Path, ...] = ()


@dataclass
class RemovePlan:
    targets: list[RemoveTarget] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(t.size_bytes for t in self.targets)

    @property
    def total_links(self) -> int:
        return sum(len(t.affected_links) for t in self.targets)


def plan_remove(config: WorkspaceConfig, refs: list[str]) -> RemovePlan:
    """Resolve and validate targets for safe removal (does not touch disk)."""
    if not refs:
        raise ValueError("Provide at least one model path or name to remove")

    protected = _protected_paths(config)
    seen: set[Path] = set()
    plan = RemovePlan()

    for ref in refs:
        target = resolve_model_target(config, ref)
        resolved = target.resolve() if target.exists() else target
        if resolved in protected:
            raise ValueError(f"Refusing to remove protected workspace path: {resolved}")
        # Refuse removing any ancestor of config.root
        if resolved in config.root.resolve().parents:
            raise ValueError(f"Refusing to remove ancestor of workspace root: {resolved}")
        if resolved in seen:
            continue
        seen.add(resolved)
        is_dir = resolved.is_dir() and not resolved.is_symlink()
        plan.targets.append(
            RemoveTarget(
                path=resolved,
                is_dir=is_dir,
                size_bytes=_path_size(resolved),
                affected_links=tuple(_find_affected_all_links(config, resolved)),
            )
        )

    return plan


def execute_remove(
    plan: RemovePlan,
    *,
    apply: bool = False,
    prune_links: bool = True,
) -> tuple[int, int, int, list[tuple[Path, str]]]:
    """Execute a ``RemovePlan``. Returns ``(removed_count, pruned_links, bytes_freed, errors)``."""
    if not apply:
        return 0, 0, 0, []

    removed = 0
    pruned = 0
    freed = 0
    errors: list[tuple[Path, str]] = []

    for item in plan.targets:
        try:
            if item.is_dir:
                shutil.rmtree(item.path)
            else:
                item.path.unlink()
            removed += 1
            freed += item.size_bytes
        except OSError as exc:
            errors.append((item.path, str(exc)))
            continue

        if prune_links:
            for link in item.affected_links:
                try:
                    if link.is_symlink():
                        link.unlink()
                        pruned += 1
                except OSError as exc:
                    errors.append((link, str(exc)))

    return removed, pruned, freed, errors


@dataclass(frozen=True)
class MovePlan:
    source: Path
    destination: Path
    is_dir: bool
    size_bytes: int
    affected_links: tuple[tuple[Path, Path], ...] = ()


def plan_move(
    config: WorkspaceConfig,
    source_ref: str,
    dest_ref: str,
    *,
    force: bool = False,
) -> MovePlan:
    """Plan a safe model move/recategorize without touching disk."""
    source = resolve_model_target(config, source_ref)
    resolved_src = source.resolve()
    protected = _protected_paths(config)
    if resolved_src in protected or resolved_src in config.root.resolve().parents:
        raise ValueError(f"Refusing to move protected workspace path: {resolved_src}")

    raw_dest = dest_ref.strip()
    if not raw_dest:
        raise ValueError("Destination cannot be empty")

    # Determine destination path: category shorthand vs explicit path
    dest_path: Path
    if raw_dest in config.category_dirs:
        dest_dir = config.category_dirs[raw_dest].expanduser().resolve()
        dest_path = dest_dir / resolved_src.name
    elif "/" not in raw_dest and not raw_dest.startswith(".") and (config.root / raw_dest).is_dir():
        dest_path = (config.root / raw_dest).resolve() / resolved_src.name
    else:
        candidate = Path(raw_dest).expanduser()
        if not candidate.is_absolute() and not raw_dest.startswith((".", "/")):
            candidate = config.root / candidate
        candidate = candidate.resolve()
        if candidate.is_dir():
            dest_path = candidate / resolved_src.name
        else:
            dest_path = candidate

    if dest_path == resolved_src:
        raise ValueError(f"Source and destination are the same path: {resolved_src}")

    is_dir = resolved_src.is_dir() and not resolved_src.is_symlink()
    if is_dir and resolved_src in dest_path.parents:
        raise ValueError(f"Cannot move directory into itself: {resolved_src} -> {dest_path}")

    if dest_path.exists() and not force:
        raise FileExistsError(
            f"Destination already exists: {dest_path} (pass --force to overwrite)"
        )

    # Compute symlink updates in all_dir
    link_updates: list[tuple[Path, Path]] = []
    for link in _find_affected_all_links(config, resolved_src):
        old_target = link.resolve()
        if old_target == resolved_src:
            new_target = dest_path
        else:
            rel_inside = old_target.relative_to(resolved_src)
            new_target = dest_path / rel_inside
        link_updates.append((link, new_target))

    return MovePlan(
        source=resolved_src,
        destination=dest_path,
        is_dir=is_dir,
        size_bytes=_path_size(resolved_src),
        affected_links=tuple(link_updates),
    )


def execute_move(
    plan: MovePlan,
    *,
    apply: bool = False,
    force: bool = False,
    update_links: bool = True,
) -> tuple[bool, int, list[tuple[Path, str]]]:
    """Execute a ``MovePlan``. Returns ``(moved, updated_links, errors)``."""
    if not apply:
        return False, 0, []

    errors: list[tuple[Path, str]] = []
    try:
        plan.destination.parent.mkdir(parents=True, exist_ok=True)
        if plan.destination.exists() and force:
            if plan.destination.is_dir() and not plan.destination.is_symlink():
                shutil.rmtree(plan.destination)
            else:
                plan.destination.unlink()
        shutil.move(str(plan.source), str(plan.destination))
    except OSError as exc:
        errors.append((plan.source, str(exc)))
        return False, 0, errors

    updated = 0
    if update_links:
        for link_path, new_target in plan.affected_links:
            try:
                if link_path.is_symlink():
                    link_path.unlink()
                link_path.symlink_to(new_target)
                updated += 1
            except OSError as exc:
                errors.append((link_path, str(exc)))

    return True, updated, errors
