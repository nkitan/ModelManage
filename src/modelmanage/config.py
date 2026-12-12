"""Configuration and workspace path resolution for ModelManage."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_PATH_KEY_ALIASES: dict[str, str] = {
    "root": "root",
    "models_root": "root",
    "models_dir": "root",
    "dws_dir": "dws_dir",
    "dws": "dws_dir",
    "ts_dir": "ts_dir",
    "ts": "ts_dir",
    "all_dir": "all_dir",
    "all": "all_dir",
    "datasets_dir": "datasets_dir",
    "datasets_root": "datasets_dir",
    "datasets": "datasets_dir",
}

_GENERAL_SECTIONS = {"", "default", "paths", "modelmanage", "mm"}


def default_config_paths(cwd: Path | None = None) -> list[Path]:
    """Return default config file locations in priority order (highest first).

    Priority 1: ``~/.config/mm/mm.conf``
    Priority 2: ``../mm.conf`` (relative to ``cwd`` or current working directory)
    """
    base_cwd = (cwd or Path.cwd()).expanduser().resolve()
    return [
        Path.home() / ".config" / "mm" / "mm.conf",
        base_cwd.parent / "mm.conf",
    ]


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _resolve_conf_path(raw_value: str, base_dir: Path) -> Path:
    expanded = Path(raw_value).expanduser()
    if expanded.is_absolute():
        return expanded.resolve()
    return (base_dir / expanded).resolve()


@dataclass(frozen=True)
class ParsedConfigFile:
    """Paths loaded from a single ``mm.conf`` file."""

    source: Path
    paths: dict[str, Path] = field(default_factory=dict)
    category_dirs: dict[str, Path] = field(default_factory=dict)


def parse_config_file(path: Path) -> ParsedConfigFile:
    """Parse an ``mm.conf`` file into resolved workspace and category paths."""
    resolved_file = path.expanduser().resolve()
    if resolved_file.is_dir():
        raise ValueError(f"Config path is a directory, expected a file: {resolved_file}")
    try:
        text = resolved_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read config file {resolved_file}: {exc}") from exc

    base_dir = resolved_file.parent
    paths: dict[str, Path] = {}
    category_dirs: dict[str, Path] = {}
    section = ""

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue

        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue

        if "=" not in line:
            raise ValueError(
                f"Invalid config syntax in {resolved_file}:{line_no} (expected 'key = value')"
            )

        raw_key, raw_val = line.split("=", 1)
        key = raw_key.strip()
        val = _unquote(raw_val.strip())
        if not key:
            raise ValueError(f"Empty config key in {resolved_file}:{line_no}")
        if not val:
            continue

        if section == "categories":
            cat_name = key.strip().strip("/")
            if not cat_name:
                raise ValueError(f"Empty category name in {resolved_file}:{line_no}")
            category_dirs[cat_name] = _resolve_conf_path(val, base_dir)
            continue

        if section not in _GENERAL_SECTIONS:
            raise ValueError(
                f"Unknown config section '[{section}]' in {resolved_file}:{line_no}"
            )

        canonical = _PATH_KEY_ALIASES.get(key.lower().replace("-", "_"))
        if canonical is None:
            raise ValueError(f"Unknown config key '{key}' in {resolved_file}:{line_no}")
        paths[canonical] = _resolve_conf_path(val, base_dir)

    return ParsedConfigFile(
        source=resolved_file,
        paths=paths,
        category_dirs=category_dirs,
    )


def load_config_files(
    config_paths: list[Path] | None = None,
    *,
    cwd: Path | None = None,
) -> tuple[dict[str, Path], dict[str, Path], tuple[Path, ...]]:
    """Load config files in priority order (first file in list has highest priority)."""
    candidates = config_paths if config_paths is not None else default_config_paths(cwd=cwd)
    merged_paths: dict[str, Path] = {}
    merged_categories: dict[str, Path] = {}
    loaded_sources: list[Path] = []
    seen: set[Path] = set()

    # Apply lowest priority first so higher-priority files override per key.
    ordered: list[Path] = []
    for candidate in candidates:
        resolved = candidate.expanduser().resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        ordered.append(resolved)

    for conf_path in reversed(ordered):
        if not conf_path.exists():
            continue
        parsed = parse_config_file(conf_path)
        merged_paths.update(parsed.paths)
        merged_categories.update(parsed.category_dirs)
        loaded_sources.append(parsed.source)

    loaded_sources.reverse()
    return merged_paths, merged_categories, tuple(loaded_sources)


@dataclass(frozen=True)
class WorkspaceConfig:
    """Resolved paths for a model library workspace."""

    root: Path
    dws_dir: Path
    ts_dir: Path
    all_dir: Path
    datasets_dir: Path
    category_dirs: dict[str, Path] = field(default_factory=dict)
    config_files: tuple[Path, ...] = ()

    @classmethod
    def resolve(
        cls,
        root: str | Path | None = None,
        dws_dir: str | Path | None = None,
        ts_dir: str | Path | None = None,
        all_dir: str | Path | None = None,
        datasets_dir: str | Path | None = None,
        config_file: str | Path | None = None,
        config_paths: list[Path] | None = None,
    ) -> "WorkspaceConfig":
        """Resolve workspace paths from CLI args, env vars, mm.conf files, or CWD.

        Precedence (highest to lowest):
        1. Explicit CLI arguments
        2. ``MODELMANAGE_*`` environment variables
        3. Config files: ``~/.config/mm/mm.conf`` (priority 1), then ``../mm.conf`` (priority 2)
           (or the explicit ``config_file`` if provided)
        4. Derived defaults from CWD / ``root``
        """
        if config_file is not None:
            explicit = Path(config_file).expanduser().resolve()
            if not explicit.exists():
                raise FileNotFoundError(f"Config file not found: {explicit}")
            conf_paths, cat_dirs, loaded = load_config_files([explicit])
        else:
            conf_paths, cat_dirs, loaded = load_config_files(config_paths)

        if root is not None:
            resolved_root = Path(root).expanduser().resolve()
        elif env_root := os.environ.get("MODELMANAGE_ROOT"):
            resolved_root = Path(env_root).expanduser().resolve()
        elif "root" in conf_paths:
            resolved_root = conf_paths["root"]
        else:
            resolved_root = Path.cwd().resolve()

        if dws_dir is not None:
            resolved_dws = Path(dws_dir).expanduser().resolve()
        elif env_dws := os.environ.get("MODELMANAGE_DWS_DIR"):
            resolved_dws = Path(env_dws).expanduser().resolve()
        elif "dws_dir" in conf_paths:
            resolved_dws = conf_paths["dws_dir"]
        else:
            resolved_dws = resolved_root / "dws"

        if ts_dir is not None:
            resolved_ts = Path(ts_dir).expanduser().resolve()
        elif env_ts := os.environ.get("MODELMANAGE_TS_DIR"):
            resolved_ts = Path(env_ts).expanduser().resolve()
        elif "ts_dir" in conf_paths:
            resolved_ts = conf_paths["ts_dir"]
        else:
            resolved_ts = resolved_dws / "ts"

        if all_dir is not None:
            resolved_all = Path(all_dir).expanduser().resolve()
        elif env_all := os.environ.get("MODELMANAGE_ALL_DIR"):
            resolved_all = Path(env_all).expanduser().resolve()
        elif "all_dir" in conf_paths:
            resolved_all = conf_paths["all_dir"]
        else:
            resolved_all = resolved_root / "all"

        if datasets_dir is not None:
            resolved_datasets = Path(datasets_dir).expanduser().resolve()
        elif env_datasets := os.environ.get("MODELMANAGE_DATASETS_DIR"):
            resolved_datasets = Path(env_datasets).expanduser().resolve()
        elif "datasets_dir" in conf_paths:
            resolved_datasets = conf_paths["datasets_dir"]
        else:
            resolved_datasets = resolved_root.parent / "datasets"

        return cls(
            root=resolved_root,
            dws_dir=resolved_dws,
            ts_dir=resolved_ts,
            all_dir=resolved_all,
            datasets_dir=resolved_datasets,
            category_dirs=cat_dirs,
            config_files=loaded,
        )


def xdg_cache_dir() -> Path:
    """Return the XDG cache directory for ModelManage."""
    base = os.environ.get("XDG_CACHE_HOME")
    if not base:
        base = str(Path.home() / ".cache")
    return Path(base) / "modelmanage"
