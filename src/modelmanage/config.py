"""Configuration and workspace path resolution for ModelManage."""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .fs import path_exists, path_is_dir, path_is_file

DEFAULT_EDITOR = "nvim"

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

_SCALAR_KEY_ALIASES: dict[str, str] = {
    "editor": "editor",
    "default_editor": "editor",
    "sync_endpoint": "sync_endpoint",
    "endpoint": "sync_endpoint",
    "system_tag": "system_tag",
}

_GENERAL_SECTIONS = {"", "default", "paths", "modelmanage", "mm", "model_manage"}
_TEMPLATE_VAR_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_-]*)\}")


def _resolve_executable_path(executable_path: Path | None = None) -> Path | None:
    if executable_path is not None:
        return executable_path.expanduser().resolve()
    argv0 = sys.argv[0] if sys.argv else ""
    if not argv0 or argv0 in {"-c", "-m"}:
        return None
    candidate = Path(argv0).expanduser()
    if path_is_file(candidate):
        return candidate.resolve()
    return None


def default_config_paths(
    cwd: Path | None = None,
    *,
    executable_path: Path | None = None,
) -> list[Path]:
    """Return default config file locations in priority order (highest first).

    Priority 1: ``~/.config/mm/mm.conf``
    Priority 2: ``../mm.conf`` when ``cwd`` is a ``models`` directory (portable drive layout)
    Priority 3: ``<repo>/mm.conf`` when the executable runs from ``<repo>/dist/mm``
    """
    base_cwd = (cwd or Path.cwd()).expanduser().resolve()
    paths: list[Path] = [Path.home() / ".config" / "mm" / "mm.conf"]

    # Portable external-drive layout: <mount>/models (CWD) + <mount>/mm.conf.
    # Guard against guessing arbitrary parent directories (e.g. ~/.config/mm).
    if base_cwd.name.lower() == "models":
        cwd_parent_conf = (base_cwd.parent / "mm.conf").resolve()
        if cwd_parent_conf not in paths:
            paths.append(cwd_parent_conf)

    # Repo checkout/zipapp layout: <repo>/dist/mm -> <repo>/mm.conf.
    # Guard against arbitrary grandparent paths (e.g. ~/.local/bin/mm).
    exe = _resolve_executable_path(executable_path)
    if (
        exe is not None
        and exe.parent.name.lower() == "dist"
        and exe.name.lower() == "mm"
    ):
        exe_repo_conf = (exe.parent.parent / "mm.conf").resolve()
        if exe_repo_conf not in paths:
            paths.append(exe_repo_conf)
    return paths


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _expand_templates(
    value: str,
    variables: dict[str, str],
    source: Path,
    line_no: int,
) -> str:
    def _replace(match: re.Match[str]) -> str:
        raw_name = match.group(1)
        norm = raw_name.lower().replace("-", "_")
        if norm not in variables:
            raise ValueError(
                f"Unknown template variable '{{{raw_name}}}' in {source}:{line_no}"
            )
        return variables[norm]

    return _TEMPLATE_VAR_RE.sub(_replace, value)


def normalize_path(raw_value: str | Path, base_dir: Path | None = None) -> Path:
    """Normalize ``.``/``..`` lexically without touching the filesystem.

    Config paths often point at unmounted external drives (including autofs
    mounts). Calling ``Path.resolve()`` there can block waiting for an automount.
    """
    expanded = Path(raw_value).expanduser()
    if not expanded.is_absolute():
        expanded = (base_dir or Path.cwd()) / expanded
    return Path(os.path.normpath(str(expanded)))


def _resolve_conf_path(raw_value: str, base_dir: Path) -> Path:
    return normalize_path(raw_value, base_dir)


@dataclass(frozen=True)
class ParsedConfigFile:
    """Paths and settings loaded from a single ``mm.conf`` file."""

    source: Path
    paths: dict[str, Path] = field(default_factory=dict)
    category_dirs: dict[str, Path] = field(default_factory=dict)
    variables: dict[str, str] = field(default_factory=dict)
    settings: dict[str, str] = field(default_factory=dict)
    model_store_paths: tuple[Path, ...] | None = None


def _parse_model_store_paths(
    raw_value: str,
    base_dir: Path,
    source: Path,
    line_no: int,
) -> tuple[Path, ...]:
    """Parse ``model_store_paths`` as a JSON list (or a single/comma-separated path)."""
    text = raw_value.strip()
    if not text:
        return ()
    if text.startswith("["):
        try:
            items = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid model_store_paths JSON list in {source}:{line_no}: {exc}"
            ) from exc
        if not isinstance(items, list):
            raise ValueError(
                f"Invalid model_store_paths in {source}:{line_no} (expected a JSON list of paths)"
            )
    else:
        items = text.split(",")

    resolved_paths: list[Path] = []
    for item in items:
        if not isinstance(item, str):
            raise ValueError(
                f"Invalid model_store_paths entry in {source}:{line_no}: expected string paths"
            )
        cleaned = item.strip()
        if not cleaned:
            raise ValueError(
                f"Empty model_store_paths entry in {source}:{line_no}"
            )
        resolved = _resolve_conf_path(cleaned, base_dir)
        if resolved not in resolved_paths:
            resolved_paths.append(resolved)
    return tuple(resolved_paths)


def parse_config_file(
    path: Path,
    *,
    initial_vars: dict[str, str] | None = None,
) -> ParsedConfigFile:
    """Parse an ``mm.conf`` file into resolved workspace and category paths.

    Relative paths are resolved relative to the directory containing ``path``.
    Values may reference previously defined keys or ``{config_dir}`` via ``{var}``.
    """
    resolved_file = path.expanduser().resolve()
    if path_is_dir(resolved_file):
        raise ValueError(f"Config path is a directory, expected a file: {resolved_file}")
    try:
        text = resolved_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read config file {resolved_file}: {exc}") from exc

    base_dir = resolved_file.parent
    paths: dict[str, Path] = {}
    category_dirs: dict[str, Path] = {}
    settings: dict[str, str] = {}
    model_store_paths: tuple[Path, ...] | None = None
    variables: dict[str, str] = dict(initial_vars or {})
    variables["config_dir"] = str(base_dir)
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

        expanded_val = _expand_templates(val, variables, resolved_file, line_no)

        if section == "categories":
            cat_name = key.strip().strip("/")
            if not cat_name:
                raise ValueError(f"Empty category name in {resolved_file}:{line_no}")
            category_dirs[cat_name] = _resolve_conf_path(expanded_val, base_dir)
            continue

        if section not in _GENERAL_SECTIONS:
            raise ValueError(
                f"Unknown config section '[{section}]' in {resolved_file}:{line_no}"
            )

        norm_key = key.lower().replace("-", "_")
        if norm_key == "model_store_paths":
            parsed_store_paths = _parse_model_store_paths(
                expanded_val, base_dir, resolved_file, line_no
            )
            model_store_paths = parsed_store_paths
            settings["model_store_paths"] = json.dumps([str(p) for p in parsed_store_paths])
            continue
        scalar_canonical = _SCALAR_KEY_ALIASES.get(norm_key)
        if scalar_canonical is not None:
            settings[scalar_canonical] = expanded_val
            variables[norm_key] = expanded_val
            if scalar_canonical not in variables:
                variables[scalar_canonical] = expanded_val
            continue

        canonical = _PATH_KEY_ALIASES.get(norm_key)
        if canonical is None:
            raise ValueError(f"Unknown config key '{key}' in {resolved_file}:{line_no}")
        resolved_val = _resolve_conf_path(expanded_val, base_dir)
        paths[canonical] = resolved_val
        variables[norm_key] = str(resolved_val)
        if canonical not in variables:
            variables[canonical] = str(resolved_val)

    return ParsedConfigFile(
        source=resolved_file,
        paths=paths,
        category_dirs=category_dirs,
        variables=variables,
        settings=settings,
        model_store_paths=model_store_paths,
    )


def load_config_files(
    config_paths: list[Path] | None = None,
    *,
    cwd: Path | None = None,
) -> tuple[dict[str, Path], dict[str, Path], dict[str, str], tuple[Path, ...]]:
    """Load config files in priority order (first file in list has highest priority)."""
    candidates = config_paths if config_paths is not None else default_config_paths(cwd=cwd)
    merged_paths: dict[str, Path] = {}
    merged_categories: dict[str, Path] = {}
    merged_settings: dict[str, str] = {}
    merged_vars: dict[str, str] = {}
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
        if not path_exists(conf_path):
            continue
        parsed = parse_config_file(conf_path, initial_vars=merged_vars)
        merged_paths.update(parsed.paths)
        merged_categories.update(parsed.category_dirs)
        merged_settings.update(parsed.settings)
        merged_vars.update(parsed.variables)
        loaded_sources.append(parsed.source)

    loaded_sources.reverse()
    return merged_paths, merged_categories, merged_settings, tuple(loaded_sources)


def _dedupe_paths(paths: list[Path]) -> tuple[Path, ...]:
    unique: list[Path] = []
    for path in paths:
        if path not in unique:
            unique.append(path)
    return tuple(unique)


def _decode_model_store_paths(raw: str | None) -> tuple[Path, ...]:
    """Decode persisted ``model_store_paths`` JSON from merged config settings."""
    if not raw:
        return ()
    try:
        items = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid model_store_paths setting: {raw!r}") from exc
    if not isinstance(items, list):
        raise ValueError("Invalid model_store_paths setting: expected JSON list")
    paths: list[Path] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            continue
        paths.append(normalize_path(item.strip()))
    return _dedupe_paths(paths)


def _parse_env_path_list(raw: str) -> tuple[Path, ...]:
    """Parse ``MODELMANAGE_MODEL_STORE_PATHS`` separated by ``os.pathsep``."""
    paths = [
        normalize_path(item.strip())
        for item in raw.split(os.pathsep)
        if item.strip()
    ]
    return _dedupe_paths(paths)


@dataclass(frozen=True)
class WorkspaceConfig:
    """Resolved paths and settings for a model library workspace."""

    root: Path
    dws_dir: Path
    ts_dir: Path
    all_dir: Path
    datasets_dir: Path
    category_dirs: dict[str, Path] = field(default_factory=dict)
    config_files: tuple[Path, ...] = ()
    editor: str = DEFAULT_EDITOR
    sync_endpoint: str | None = None
    system_tag: str | None = None
    model_store_paths: tuple[Path, ...] = ()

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
        editor: str | None = None,
    ) -> "WorkspaceConfig":
        """Resolve workspace paths from CLI args, env vars, mm.conf files, or CWD.

        Precedence (highest to lowest):
        1. Explicit CLI arguments
        2. ``MODELMANAGE_*`` environment variables (including ``MODELMANAGE_CONF``)
        3. Config files: ``--config``, else ``MODELMANAGE_CONF``, else default search:
           ``~/.config/mm/mm.conf`` (priority 1), portable ``../mm.conf`` when CWD
           is a ``models`` directory (priority 2), and repo ``mm.conf`` for
           ``<repo>/dist/mm`` (priority 3)
        4. Derived defaults from CWD / ``root``
        """
        if config_file is not None:
            explicit = Path(config_file).expanduser().resolve()
            if not path_exists(explicit):
                raise FileNotFoundError(f"Config file not found: {explicit}")
            conf_paths, cat_dirs, conf_settings, loaded = load_config_files([explicit])
        elif config_paths is not None:
            conf_paths, cat_dirs, conf_settings, loaded = load_config_files(config_paths)
        elif env_conf := os.environ.get("MODELMANAGE_CONF", "").strip():
            explicit = Path(env_conf).expanduser().resolve()
            if not path_exists(explicit):
                raise FileNotFoundError(
                    f"Config file not found (MODELMANAGE_CONF): {explicit}"
                )
            conf_paths, cat_dirs, conf_settings, loaded = load_config_files([explicit])
        else:
            conf_paths, cat_dirs, conf_settings, loaded = load_config_files(None)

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

        if editor is not None and editor.strip():
            resolved_editor = editor.strip()
        elif env_editor := os.environ.get("MODELMANAGE_EDITOR", "").strip():
            resolved_editor = env_editor
        elif "editor" in conf_settings:
            resolved_editor = conf_settings["editor"]
        else:
            resolved_editor = DEFAULT_EDITOR

        resolved_sync_endpoint = (
            os.environ.get("MODELMANAGE_SYNC_ENDPOINT", "").strip()
            or conf_settings.get("sync_endpoint", "").strip()
            or None
        )
        resolved_system_tag = (
            os.environ.get("MODELMANAGE_SYSTEM_TAG", "").strip()
            or conf_settings.get("system_tag", "").strip()
            or None
        )

        env_store_paths = os.environ.get("MODELMANAGE_MODEL_STORE_PATHS", "").strip()
        if env_store_paths:
            resolved_model_store_paths = _parse_env_path_list(env_store_paths)
        else:
            resolved_model_store_paths = _decode_model_store_paths(
                conf_settings.get("model_store_paths")
            )

        return cls(
            root=resolved_root,
            dws_dir=resolved_dws,
            ts_dir=resolved_ts,
            all_dir=resolved_all,
            datasets_dir=resolved_datasets,
            category_dirs=cat_dirs,
            config_files=loaded,
            editor=resolved_editor,
            sync_endpoint=resolved_sync_endpoint,
            system_tag=resolved_system_tag,
            model_store_paths=resolved_model_store_paths,
        )


def xdg_cache_dir() -> Path:
    """Return the XDG cache directory for ModelManage."""
    base = os.environ.get("XDG_CACHE_HOME")
    if not base:
        base = str(Path.home() / ".cache")
    return Path(base) / "modelmanage"
