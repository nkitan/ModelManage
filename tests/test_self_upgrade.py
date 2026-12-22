"""Tests for ModelManage self-upgrade command."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from modelmanage.cli import main


class TestSelfUpgrade(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parent.parent

    def setUp(self) -> None:
        self._old_no_color = os.environ.get("NO_COLOR")
        self._old_conf = os.environ.get("MODELMANAGE_CONF")
        os.environ["NO_COLOR"] = "1"
        self._confdir = tempfile.TemporaryDirectory()
        conf = Path(self._confdir.name) / "mm.conf"
        conf.write_text("root = ./models\n", encoding="utf-8")
        os.environ["MODELMANAGE_CONF"] = str(conf)

    def tearDown(self) -> None:
        if self._old_no_color is None:
            os.environ.pop("NO_COLOR", None)
        else:
            os.environ["NO_COLOR"] = self._old_no_color
        if self._old_conf is None:
            os.environ.pop("MODELMANAGE_CONF", None)
        else:
            os.environ["MODELMANAGE_CONF"] = self._old_conf
        self._confdir.cleanup()

    def _git(self, repo: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    def test_self_upgrade_dry_run(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["self-upgrade", "--dry-run"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("Dry run: self-upgrade plan", out)
        self.assertIn("method", out)

    def test_self_upgrade_rejects_invalid_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with redirect_stderr(err):
                rc = main(["self-upgrade", "--repo", tmp, "--dry-run"])
            self.assertEqual(rc, 1)
            self.assertIn("not a valid ModelManage git checkout", err.getvalue())

    def test_self_upgrade_check_dirty_guard_and_zipapp_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            upstream = tmp_path / "upstream"
            upstream.mkdir()
            subprocess.run(["git", "init", "-q", "-b", "main", str(upstream)], check=True)
            self._git(upstream, "config", "user.email", "test@example.com")
            self._git(upstream, "config", "user.name", "Test")

            shutil.copytree(self.REPO_ROOT / "src", upstream / "src")
            (upstream / "scripts").mkdir()
            shutil.copy2(
                self.REPO_ROOT / "scripts" / "build_zipapp.py",
                upstream / "scripts" / "build_zipapp.py",
            )
            self._git(upstream, "add", ".")
            self._git(upstream, "commit", "-q", "-m", "initial")

            checkout = tmp_path / "checkout"
            subprocess.run(["git", "clone", "-q", f"file://{upstream}", str(checkout)], check=True)
            self._git(checkout, "config", "user.email", "test@example.com")
            self._git(checkout, "config", "user.name", "Test")

            out_zip = tmp_path / "bin" / "mm"

            # Bump version in upstream
            init_file = upstream / "src" / "modelmanage" / "__init__.py"
            orig_ver_text = init_file.read_text(encoding="utf-8")
            init_file.write_text('__version__ = "9.9.9"\n', encoding="utf-8")
            self._git(upstream, "add", ".")
            self._git(upstream, "commit", "-q", "-m", "bump to 9.9.9")

            # --check reports update available without pulling
            buf_check = io.StringIO()
            with redirect_stdout(buf_check):
                rc_check = main([
                    "self-upgrade",
                    "--repo", str(checkout),
                    "--method", "zipapp",
                    "-o", str(out_zip),
                    "--check",
                ])
            self.assertEqual(rc_check, 0)
            self.assertIn("Update available", buf_check.getvalue())
            self.assertEqual(
                (checkout / "src" / "modelmanage" / "__init__.py").read_text(encoding="utf-8"),
                orig_ver_text,
            )

            # Dirty checkout is blocked unless --force is passed
            dirty_file = checkout / "UNTRACKED.txt"
            dirty_file.write_text("dirty\n", encoding="utf-8")
            err_dirty = io.StringIO()
            with redirect_stderr(err_dirty):
                rc_dirty = main([
                    "self-upgrade",
                    "--repo", str(checkout),
                    "--method", "zipapp",
                    "-o", str(out_zip),
                ])
            self.assertEqual(rc_dirty, 1)
            self.assertIn("uncommitted changes", err_dirty.getvalue())
            dirty_file.unlink()

            # Clean upgrade pulls and rebuilds zipapp atomically
            buf_up = io.StringIO()
            with redirect_stdout(buf_up):
                rc_up = main([
                    "self-upgrade",
                    "--repo", str(checkout),
                    "--method", "zipapp",
                    "-o", str(out_zip),
                ])
            self.assertEqual(rc_up, 0)
            self.assertIn("Upgraded ModelManage:", buf_up.getvalue())
            self.assertIn("verified:", buf_up.getvalue())
            self.assertIn("9.9.9", buf_up.getvalue())
            self.assertTrue(out_zip.is_file())

            ver_res = subprocess.run(
                [str(out_zip), "--version"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("9.9.9", ver_res.stdout)


if __name__ == "__main__":
    unittest.main()
