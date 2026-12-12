"""Configuration and workspace path resolution for ModelManage."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WorkspaceConfig:
    """Resolved paths for a model library workspace."""

    root: Path
    dws_dir: Path
    ts_dir: Path
    all_dir: Path
    datasets_dir: Path

    @classmethod
    def resolve(
        cls,
        root: str | Path | None = None,
        dws_dir: str | Path | None = None,
        ts_dir: str | Path | None = None,
        all_dir: str | Path | None = None,
        datasets_dir: str | Path | None = None,
    ) -> "WorkspaceConfig":
        """Resolve workspace paths from CLI args, environment variables, or CWD."""
        if root is not None:
            resolved_root = Path(root).expanduser().resolve()
        elif env_root := os.environ.get("MODELMANAGE_ROOT"):
            resolved_root = Path(env_root).expanduser().resolve()
        else:
            resolved_root = Path.cwd().resolve()

        if dws_dir is not None:
            resolved_dws = Path(dws_dir).expanduser().resolve()
        elif env_dws := os.environ.get("MODELMANAGE_DWS_DIR"):
            resolved_dws = Path(env_dws).expanduser().resolve()
        else:
            resolved_dws = resolved_root / "dws"

        if ts_dir is not None:
            resolved_ts = Path(ts_dir).expanduser().resolve()
        elif env_ts := os.environ.get("MODELMANAGE_TS_DIR"):
            resolved_ts = Path(env_ts).expanduser().resolve()
        else:
            resolved_ts = resolved_dws / "ts"

        if all_dir is not None:
            resolved_all = Path(all_dir).expanduser().resolve()
        elif env_all := os.environ.get("MODELMANAGE_ALL_DIR"):
            resolved_all = Path(env_all).expanduser().resolve()
        else:
            resolved_all = resolved_root / "all"

        if datasets_dir is not None:
            resolved_datasets = Path(datasets_dir).expanduser().resolve()
        elif env_datasets := os.environ.get("MODELMANAGE_DATASETS_DIR"):
            resolved_datasets = Path(env_datasets).expanduser().resolve()
        else:
            resolved_datasets = resolved_root.parent / "datasets"

        return cls(
            root=resolved_root,
            dws_dir=resolved_dws,
            ts_dir=resolved_ts,
            all_dir=resolved_all,
            datasets_dir=resolved_datasets,
        )


def xdg_cache_dir() -> Path:
    """Return the XDG cache directory for ModelManage."""
    base = os.environ.get("XDG_CACHE_HOME")
    if not base:
        base = str(Path.home() / ".cache")
    return Path(base) / "modelmanage"
