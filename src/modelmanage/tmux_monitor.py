"""Tmux session monitoring, inspection, and lifecycle helpers."""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .formatting import Style, format_duration, render_table

Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]

DIVIDER_RE = re.compile(r"^[\s=\-_#]+$")


class TmuxError(RuntimeError):
    """Raised when a tmux command fails unexpectedly."""


@dataclass(frozen=True)
class TmuxPane:
    """Information about a single tmux pane."""

    session_name: str
    window_index: int
    pane_index: int
    pane_id: str
    current_command: str
    pid: int
    current_path: str


@dataclass
class TmuxSession:
    """Information about a running tmux session."""

    name: str
    windows: int
    attached: bool
    created_epoch: int
    activity_epoch: int
    panes: list[TmuxPane] = field(default_factory=list)
    preview_lines: list[str] = field(default_factory=list)

    @property
    def primary_command(self) -> str:
        if not self.panes:
            return "-"
        commands = [p.current_command for p in self.panes if p.current_command]
        if not commands:
            return "-"
        # Prefer non-shell commands if multiple panes exist
        for cmd in commands:
            if cmd not in {"bash", "sh", "zsh", "fish"}:
                return cmd
        return commands[0]

    @property
    def last_status_line(self) -> str:
        for line in reversed(self.preview_lines):
            stripped = line.strip()
            if not stripped or DIVIDER_RE.match(stripped):
                continue
            return stripped
        return "-"

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "windows": self.windows,
            "attached": self.attached,
            "created_epoch": self.created_epoch,
            "activity_epoch": self.activity_epoch,
            "primary_command": self.primary_command,
            "last_status_line": self.last_status_line,
            "panes": [
                {
                    "pane_id": p.pane_id,
                    "window_index": p.window_index,
                    "pane_index": p.pane_index,
                    "current_command": p.current_command,
                    "pid": p.pid,
                    "current_path": p.current_path,
                }
                for p in self.panes
            ],
        }


def _default_runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def tmux_available() -> bool:
    """Return True if the `tmux` executable is on PATH."""
    return shutil.which("tmux") is not None


def _is_no_server_error(stderr: str) -> bool:
    lowered = stderr.lower()
    return (
        "no server running" in lowered
        or "no current client" in lowered
        or "error connecting to" in lowered
        and "no such file or directory" in lowered
    )


def list_panes(
    session_name: str | None = None,
    *,
    runner: Runner = _default_runner,
) -> list[TmuxPane]:
    """List tmux panes across all sessions or for a single session."""
    fmt = "#{session_name}\t#{window_index}\t#{pane_index}\t#{pane_id}\t#{pane_current_command}\t#{pane_pid}\t#{pane_current_path}"
    cmd = ["tmux", "list-panes", "-F", fmt]
    if session_name:
        cmd.extend(["-s", "-t", session_name])
    else:
        cmd.append("-a")

    proc = runner(cmd)
    if proc.returncode != 0:
        if _is_no_server_error(proc.stderr):
            return []
        raise TmuxError(proc.stderr.strip() or f"tmux exited with code {proc.returncode}")

    panes: list[TmuxPane] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        panes.append(
            TmuxPane(
                session_name=parts[0],
                window_index=int(parts[1]),
                pane_index=int(parts[2]),
                pane_id=parts[3],
                current_command=parts[4],
                pid=int(parts[5]),
                current_path=parts[6],
            )
        )
    return panes


def capture_pane(
    target: str,
    *,
    lines: int = 30,
    runner: Runner = _default_runner,
) -> list[str]:
    """Capture the last `lines` of text from a tmux session or pane target."""
    cmd = ["tmux", "capture-pane", "-p", "-J", "-t", target, "-S", f"-{max(1, lines)}"]
    proc = runner(cmd)
    if proc.returncode != 0:
        raise TmuxError(proc.stderr.strip() or f"Failed to capture pane {target}")
    raw_lines = proc.stdout.splitlines()
    # Trim trailing blank lines while preserving internal formatting
    while raw_lines and not raw_lines[-1].strip():
        raw_lines.pop()
    return raw_lines[-lines:]


def list_sessions(
    *,
    pattern: str | None = None,
    include_preview: bool = True,
    preview_lines: int = 12,
    runner: Runner = _default_runner,
) -> list[TmuxSession]:
    """Return running tmux sessions, optionally filtered by glob pattern."""
    if runner is _default_runner and not tmux_available():
        raise TmuxError("tmux is not installed or not on PATH.")

    fmt = "#{session_name}\t#{session_windows}\t#{session_attached}\t#{session_created}\t#{session_activity}"
    proc = runner(["tmux", "list-sessions", "-F", fmt])
    if proc.returncode != 0:
        if _is_no_server_error(proc.stderr):
            return []
        raise TmuxError(proc.stderr.strip() or f"tmux exited with code {proc.returncode}")

    panes_by_session: dict[str, list[TmuxPane]] = {}
    for pane in list_panes(runner=runner):
        panes_by_session.setdefault(pane.session_name, []).append(pane)

    sessions: list[TmuxSession] = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 5:
            continue
        name = parts[0]
        if pattern and not fnmatch.fnmatch(name, pattern):
            continue
        session = TmuxSession(
            name=name,
            windows=int(parts[1]),
            attached=parts[2] not in {"0", ""},
            created_epoch=int(parts[3]) if parts[3].isdigit() else 0,
            activity_epoch=int(parts[4]) if parts[4].isdigit() else 0,
            panes=panes_by_session.get(name, []),
        )
        if include_preview:
            try:
                session.preview_lines = capture_pane(
                    name, lines=preview_lines, runner=runner
                )
            except TmuxError:
                session.preview_lines = []
        sessions.append(session)

    sessions.sort(key=lambda s: s.name)
    return sessions


def session_exists(session_name: str, *, runner: Runner = _default_runner) -> bool:
    """Return True if a tmux session with `session_name` exists."""
    proc = runner(["tmux", "has-session", "-t", session_name])
    return proc.returncode == 0


def start_script_session(
    script_path: Path,
    session_name: str,
    *,
    script_args: list[str] | None = None,
    runner: Runner = _default_runner,
) -> None:
    """Launch a bash script in a new detached tmux session."""
    if not script_path.is_file():
        raise FileNotFoundError(f"Script not found: {script_path}")
    if session_exists(session_name, runner=runner):
        raise TmuxError(
            f"tmux session '{session_name}' already exists. "
            f"Attach with: tmux attach -t {session_name}"
        )
    resolved = str(script_path.resolve())
    cmd = ["tmux", "new-session", "-d", "-s", session_name, "bash", resolved]
    if script_args:
        cmd.extend(script_args)
    proc = runner(cmd)
    if proc.returncode != 0:
        raise TmuxError(proc.stderr.strip() or f"Failed to start tmux session {session_name}")


def kill_session(session_name: str, *, runner: Runner = _default_runner) -> None:
    """Kill a running tmux session."""
    proc = runner(["tmux", "kill-session", "-t", session_name])
    if proc.returncode != 0:
        raise TmuxError(proc.stderr.strip() or f"Failed to kill tmux session {session_name}")


def attach_session(session_name: str) -> int:
    """Attach interactively to a tmux session (or switch-client if already inside tmux)."""
    if not tmux_available():
        raise TmuxError("tmux is not installed or not on PATH.")
    subcmd = "switch-client" if os.environ.get("TMUX") else "attach-session"
    proc = subprocess.run(["tmux", subcmd, "-t", session_name], check=False)
    return proc.returncode


def render_sessions_table(sessions: list[TmuxSession], now: float | None = None) -> str:
    """Render a summary table of tmux sessions."""
    now_ts = time.time() if now is None else now
    rows: list[list[str]] = []
    for s in sessions:
        uptime = format_duration(now_ts - s.created_epoch) if s.created_epoch else "-"
        state = "attached" if s.attached else "detached"
        last_line = s.last_status_line
        if len(last_line) > 72:
            last_line = last_line[:69] + "..."
        rows.append([s.name, state, str(s.windows), s.primary_command, uptime, last_line])
    return render_table(
        ["SESSION", "STATE", "WINS", "PROCESS", "UPTIME", "LATEST OUTPUT"],
        rows,
        right_align={2},
    )


def render_watch_frame(
    sessions: list[TmuxSession],
    *,
    tail_lines: int = 5,
    now: float | None = None,
) -> str:
    """Render a full monitoring frame with summary table and per-session tail."""
    now_ts = time.time() if now is None else now
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_ts))
    parts: list[str] = [
        Style.bold(f"ModelManage Tmux Monitor  ({timestamp})"),
        "",
    ]
    if not sessions:
        parts.append(Style.dim("No matching tmux sessions are currently running."))
        return "\n".join(parts)

    parts.append(render_sessions_table(sessions, now=now_ts))
    if tail_lines > 0:
        for s in sessions:
            parts.append("")
            parts.append(Style.cyan(f"--- {s.name} ({s.primary_command}) ---"))
            tail = [ln for ln in s.preview_lines if ln.strip()][-tail_lines:]
            if not tail:
                parts.append(Style.dim("  (no output yet)"))
            else:
                for ln in tail:
                    parts.append(f"  {ln}")
    return "\n".join(parts)


def watch_sessions(
    *,
    pattern: str | None = None,
    interval: float = 2.0,
    tail_lines: int = 5,
    once: bool = False,
    runner: Runner = _default_runner,
    stream=None,
) -> int:
    """Continuously display a live dashboard of running tmux sessions."""
    out = stream or sys.stdout
    try:
        while True:
            sessions = list_sessions(
                pattern=pattern,
                include_preview=True,
                preview_lines=max(12, tail_lines * 2),
                runner=runner,
            )
            frame = render_watch_frame(sessions, tail_lines=tail_lines)
            if not once and hasattr(out, "isatty") and out.isatty():
                out.write("\033[2J\033[H")
            out.write(frame + "\n")
            if not once:
                out.write(Style.dim(f"\nRefreshing every {interval:g}s. Press Ctrl+C to exit.\n"))
            out.flush()
            if once:
                return 0
            time.sleep(max(0.2, interval))
    except KeyboardInterrupt:
        return 0
