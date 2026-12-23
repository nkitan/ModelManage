"""Tests for standard CLI commands, version bumps, and version-gated self-upgrade."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from modelmanage import __version__
from modelmanage.cli import main
from modelmanage.self_upgrade import parse_semver, version_is_less


class StandardCliTests(unittest.TestCase):
    def test_version_and_help_subcommands(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["version"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), f"modelmanage {__version__}")

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["help"])
        self.assertEqual(rc, 0)
        self.assertIn("self-upgrade", buf.getvalue())

    def test_semver_comparison(self) -> None:
        self.assertEqual(parse_semver("1.2.3"), (1, 2, 3))
        self.assertTrue(version_is_less("1.0.0", "1.0.1"))
        self.assertTrue(version_is_less("1.9.9", "2.0.0"))
        self.assertFalse(version_is_less("2.0.0", "1.9.9"))
        self.assertFalse(version_is_less("1.2.3", "1.2.3"))
        self.assertFalse(version_is_less("bad", "1.0.0"))


class VersionBumpHookTests(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parent.parent

    def _git(self, repo: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    def test_every_commit_auto_bumps_patch_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "src" / "modelmanage").mkdir(parents=True)
            (repo / "scripts" / "hooks").mkdir(parents=True)
            (repo / "src" / "modelmanage" / "__init__.py").write_text(
                '__version__ = "1.0.0"\n', encoding="utf-8"
            )
            (repo / "pyproject.toml").write_text(
                '[project]\nname = "modelmanage"\nversion = "1.0.0"\n', encoding="utf-8"
            )
            shutil.copy2(self.REPO_ROOT / "scripts" / "bump_version.py", repo / "scripts" / "bump_version.py")
            shutil.copy2(
                self.REPO_ROOT / "scripts" / "hooks" / "pre-commit",
                repo / "scripts" / "hooks" / "pre-commit",
            )
            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
            self._git(repo, "config", "user.email", "test@example.com")
            self._git(repo, "config", "user.name", "Test")
            self._git(repo, "config", "core.hooksPath", "scripts/hooks")
            self._git(repo, "add", ".")
            self._git(repo, "commit", "-q", "-m", "initial")
            self.assertIn('__version__ = "1.0.1"', (repo / "src/modelmanage/__init__.py").read_text())
            self.assertIn('version = "1.0.1"', (repo / "pyproject.toml").read_text())

            (repo / "README.md").write_text("docs\n", encoding="utf-8")
            self._git(repo, "add", "README.md")
            self._git(repo, "commit", "-q", "-m", "docs")
            self.assertIn('__version__ = "1.0.2"', (repo / "src/modelmanage/__init__.py").read_text())


if __name__ == "__main__":
    unittest.main()
