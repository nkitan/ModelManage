"""Workspace and local AI environment diagnostics (`mm doctor`)."""

from __future__ import annotations

import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import __version__
from .config import WorkspaceConfig
from .dedupe import HASH_ALGO
from .formatting import format_bytes
from .fs import path_exists, path_is_dir, path_is_file, path_is_symlink, path_resolve
from .tmux_monitor import Runner, TmuxError, list_sessions

WhichFn = Callable[[str], str | None]


@dataclass(frozen=True)
class CheckItem:
    """Result of a single diagnostic check."""

    section: str   # "config" | "workspace" | "tools" | "auth" | "health"
    name: str
    status: str    # "ok" | "warn" | "error" | "info"
    detail: str


@dataclass
class DoctorReport:
    """Aggregated diagnostic report."""

    checks: list[CheckItem] = field(default_factory=list)

    @property
    def ok_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "ok")

    @property
    def warn_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "warn")

    @property
    def error_count(self) -> int:
        return sum(1 for c in self.checks if c.status == "error")


def _check_dir(label: str, path: Path, *, required: bool) -> CheckItem:
    if path_is_dir(path):
        writable = os.access(path, os.W_OK)
        if writable:
            return CheckItem("workspace", label, "ok", str(path))
        return CheckItem("workspace", label, "warn", f"{path} (not writable)")
    if path_exists(path):
        return CheckItem("workspace", label, "error", f"{path} (exists but is not a directory)")
    status = "warn" if required else "info"
    return CheckItem("workspace", label, status, f"{path} (does not exist yet)")


def _check_hf_token(home: Path | None = None) -> CheckItem:
    if os.environ.get("HF_TOKEN"):
        return CheckItem("auth", "HF token", "ok", "set via $HF_TOKEN")
    if os.environ.get("HUGGING_FACE_HUB_TOKEN"):
        return CheckItem("auth", "HF token", "ok", "set via $HUGGING_FACE_HUB_TOKEN")
    base = home or Path.home()
    token_file = base / ".cache" / "huggingface" / "token"
    if path_is_file(token_file):
        try:
            if token_file.read_text(encoding="utf-8").strip():
                return CheckItem("auth", "HF token", "ok", f"found at {token_file}")
        except OSError:
            pass
    return CheckItem(
        "auth",
        "HF token",
        "info",
        "not configured (needed only for gated Hugging Face repos)",
    )


def run_doctor(
    config: WorkspaceConfig,
    *,
    which: WhichFn = shutil.which,
    tmux_runner: Runner | None = None,
    home: Path | None = None,
) -> DoctorReport:
    """Run workspace, config, tool, auth, and symlink health checks."""
    report = DoctorReport()

    # 1. Config
    report.checks.append(CheckItem("config", "version", "ok", __version__))
    if config.config_files:
        files_str = ", ".join(str(p) for p in config.config_files)
        report.checks.append(CheckItem("config", "mm.conf", "ok", files_str))
    else:
        report.checks.append(
            CheckItem("config", "mm.conf", "info", "none loaded (using env/CLI/CWD defaults)")
        )

    env_conf = os.environ.get("MODELMANAGE_CONF", "").strip()
    if env_conf:
        report.checks.append(CheckItem("config", "MODELMANAGE_CONF", "ok", env_conf))

    if config.sync_endpoint:
        report.checks.append(
            CheckItem("config", "sync_endpoint", "ok", config.sync_endpoint)
        )
    else:
        report.checks.append(
            CheckItem(
                "config",
                "sync_endpoint",
                "info",
                "not configured (set sync_endpoint under [model_manage] in mm.conf)",
            )
        )

    if config.system_tag:
        report.checks.append(
            CheckItem("config", "system_tag", "ok", config.system_tag)
        )

    # 2. Workspace directories
    report.checks.append(_check_dir("root", config.root, required=True))
    report.checks.append(_check_dir("dws_dir", config.dws_dir, required=False))
    report.checks.append(_check_dir("ts_dir", config.ts_dir, required=False))
    report.checks.append(_check_dir("all_dir", config.all_dir, required=False))
    report.checks.append(_check_dir("datasets_dir", config.datasets_dir, required=False))
    for store_path in config.model_store_paths:
        try:
            exists = path_is_dir(store_path.expanduser())
        except OSError:
            exists = False
        report.checks.append(
            CheckItem(
                "workspace",
                f"model_store_paths: {store_path}",
                "ok" if exists else "warn",
                str(store_path) if exists else f"{store_path} (does not exist)",
            )
        )

    # Free space on root mount
    probe = config.root
    while not path_exists(probe) and probe != probe.parent:
        probe = probe.parent
    if path_exists(probe):
        try:
            du = shutil.disk_usage(probe)
            free_pct = (du.free / du.total * 100.0) if du.total else 0.0
            status = "warn" if (du.free < 10 * 1024**3 or free_pct < 5.0) else "ok"
            report.checks.append(
                CheckItem(
                    "workspace",
                    "disk space",
                    status,
                    f"{format_bytes(du.free)} free / {format_bytes(du.total)} total ({free_pct:.1f}% free)",
                )
            )
        except OSError as exc:
            report.checks.append(CheckItem("workspace", "disk space", "warn", str(exc)))

    # 3. Tools
    py_ver = ".".join(map(str, sys.version_info[:3]))
    report.checks.append(CheckItem("tools", "python3", "ok", f"Python {py_ver}"))

    for tool, required in (
        ("bash", True),
        ("tmux", True),
        ("aria2c", True),
        ("git", True),
    ):
        found = which(tool)
        if found:
            report.checks.append(CheckItem("tools", tool, "ok", found))
        else:
            report.checks.append(
                CheckItem("tools", tool, "warn" if required else "info", "not found on PATH")
            )

    hf_path = which("hf") or which("huggingface-cli")
    if hf_path:
        report.checks.append(CheckItem("tools", "hf", "ok", hf_path))
    else:
        report.checks.append(CheckItem("tools", "hf", "warn", "neither 'hf' nor 'huggingface-cli' found on PATH"))

    for opt_tool in ("llama-server", "llama-cli", "ollama"):
        found = which(opt_tool)
        if found:
            report.checks.append(CheckItem("tools", opt_tool, "ok", found))
        else:
            report.checks.append(CheckItem("tools", opt_tool, "info", "not installed (optional)"))

    report.checks.append(
        CheckItem(
            "tools",
            "dedupe hash",
            "ok" if HASH_ALGO == "blake3" else "info",
            f"{HASH_ALGO}" + (" (fast C/Rust accelerator)" if HASH_ALGO == "blake3" else " (stdlib fallback; install blake3 for faster hashing)"),
        )
    )

    # 4. Auth
    report.checks.append(_check_hf_token(home=home))

    # 5. Workspace health
    if path_is_dir(config.all_dir):
        valid = 0
        dangling = 0
        try:
            all_entries = sorted(config.all_dir.iterdir())
        except OSError:
            all_entries = []
        for item in all_entries:
            if path_is_symlink(item):
                if path_exists(item):
                    valid += 1
                else:
                    dangling += 1
        if dangling > 0:
            report.checks.append(
                CheckItem(
                    "health",
                    "all/ symlinks",
                    "warn",
                    f"{valid} valid, {dangling} dangling (run 'mm link' or 'mm cleanup' to prune)",
                )
            )
        else:
            report.checks.append(
                CheckItem("health", "all/ symlinks", "ok", f"{valid} valid, 0 dangling")
            )

    if which("tmux") or tmux_runner is not None:
        try:
            sessions = (
                list_sessions(runner=tmux_runner)
                if tmux_runner is not None
                else list_sessions()
            )
            report.checks.append(
                CheckItem(
                    "health",
                    "tmux sessions",
                    "ok",
                    f"{len(sessions)} running" if sessions else "none running",
                )
            )
        except TmuxError as exc:
            report.checks.append(CheckItem("health", "tmux sessions", "warn", str(exc)))

    return report
