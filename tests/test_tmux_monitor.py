"""Tests for tmux session monitoring using a mocked command runner."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from modelmanage.tmux_monitor import (
    TmuxError,
    list_sessions,
    render_sessions_table,
    render_watch_frame,
    start_script_session,
)


def _make_mock_runner(responses: dict[tuple[str, ...], tuple[int, str, str]]):
    def runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        # Match by prefix (cmd[:2] or cmd[:3])
        for key, (rc, out, err) in responses.items():
            if tuple(cmd[: len(key)]) == key:
                return subprocess.CompletedProcess(cmd, rc, out, err)
        return subprocess.CompletedProcess(cmd, 1, "", f"unexpected command: {cmd}")

    return runner


class TmuxMonitorTests(unittest.TestCase):
    def test_no_server_running_returns_empty(self):
        runner = _make_mock_runner(
            {
                ("tmux", "list-sessions"): (
                    1,
                    "",
                    "no server running on /tmp/tmux-1000/default\n",
                ),
            }
        )
        self.assertEqual(list_sessions(runner=runner), [])

    def test_list_sessions_parses_panes_and_preview(self):
        runner = _make_mock_runner(
            {
                ("tmux", "list-sessions"): (
                    0,
                    "dw24\t1\t0\t1700000000\t1700000100\n"
                    "other\t2\t1\t1700000050\t1700000120\n",
                    "",
                ),
                ("tmux", "list-panes"): (
                    0,
                    "dw24\t0\t0\t%1\taria2c\t1234\t/mnt/modelsext/models\n"
                    "other\t0\t0\t%2\tbash\t5678\t/home/user\n",
                    "",
                ),
                ("tmux", "capture-pane", "-p", "-J", "-t", "dw24"): (
                    0,
                    "==================================================\n"
                    "Downloading: model-Q8_0.gguf\n"
                    "[#1a2b3c 1.5GiB/4.0GiB(37%) CN:16 DL:52MiB ETA:48s]\n",
                    "",
                ),
                ("tmux", "capture-pane", "-p", "-J", "-t", "other"): (
                    0,
                    "user@host:~$ \n",
                    "",
                ),
            }
        )

        sessions = list_sessions(runner=runner)
        self.assertEqual([s.name for s in sessions], ["dw24", "other"])
        self.assertEqual(sessions[0].primary_command, "aria2c")
        self.assertIn("37%", sessions[0].last_status_line)

        filtered = list_sessions(pattern="dw*", runner=runner)
        self.assertEqual([s.name for s in filtered], ["dw24"])

        table = render_sessions_table(sessions, now=1700000600)
        self.assertIn("dw24", table)
        self.assertIn("aria2c", table)

        frame = render_watch_frame(sessions, tail_lines=2, now=1700000600)
        self.assertIn("ModelManage Tmux Monitor", frame)
        self.assertIn("Downloading: model-Q8_0.gguf", frame)

    def test_unexpected_tmux_error_raises(self):
        runner = _make_mock_runner(
            {
                ("tmux", "list-sessions"): (
                    1,
                    "",
                    "directory /tmp/tmux-1000 has unsafe permissions\n",
                ),
            }
        )
        with self.assertRaises(TmuxError):
            list_sessions(runner=runner)

    def test_start_script_session_forwards_script_args(self):
        recorded: list[list[str]] = []

        def runner(cmd: list[str]) -> subprocess.CompletedProcess[str]:
            recorded.append(cmd)
            if cmd[:2] == ["tmux", "has-session"]:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "dw25.sh"
            script.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
            start_script_session(
                script,
                "dw25",
                script_args=["--umount", "--shutdown", "--umount-target", "/mnt/ext"],
                runner=runner,
            )

        self.assertEqual(
            recorded[-1],
            [
                "tmux",
                "new-session",
                "-d",
                "-s",
                "dw25",
                "bash",
                str(script.resolve()),
                "--umount",
                "--shutdown",
                "--umount-target",
                "/mnt/ext",
            ],
        )


if __name__ == "__main__":
    unittest.main()
