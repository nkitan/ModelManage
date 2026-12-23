"""Tests for building and running the standalone zipapp executable."""

from __future__ import annotations

import importlib.util
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from modelmanage import __version__

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_zipapp.py"
SETUP_SCRIPT = REPO_ROOT / "scripts" / "setup.sh"


def _load_build_module():
    spec = importlib.util.spec_from_file_location("build_zipapp", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BuildZipappTests(unittest.TestCase):
    def test_build_and_execute_zipapp(self):
        mod = _load_build_module()
        with tempfile.TemporaryDirectory() as tmp:
            out_bin = Path(tmp) / "mm"
            built = mod.build_zipapp(out_bin)
            self.assertEqual(built, out_bin.resolve())
            self.assertTrue(built.is_file())
            self.assertTrue(bool(built.stat().st_mode & stat.S_IXUSR))

            # Isolate subprocesses from the host HOME/config.
            isolated_home = Path(tmp) / "home"
            isolated_home.mkdir()
            isolated_env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(isolated_home),
            }

            # Execute directly without PYTHONPATH to confirm self-contained bundle
            ver = subprocess.run(
                [str(built), "--version"],
                capture_output=True,
                text=True,
                env=isolated_env,
                check=False,
            )
            self.assertEqual(ver.returncode, 0, msg=ver.stderr)
            self.assertIn(__version__, ver.stdout)

            # Run a real subcommand against an isolated workspace
            ws_root = Path(tmp) / "mount" / "models"
            ws_root.mkdir(parents=True)
            stats = subprocess.run(
                [sys.executable, str(built), "--root", str(ws_root), "stats"],
                capture_output=True,
                text=True,
                env=isolated_env,
                check=False,
            )
            self.assertEqual(stats.returncode, 0, msg=stats.stderr)
            self.assertIn(str((Path(tmp) / "mount" / "datasets").resolve()), stats.stdout)

    def test_build_zipapp_missing_source_raises(self):
        mod = _load_build_module()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                mod.build_zipapp(Path(tmp) / "mm", source_pkg=Path(tmp) / "missing")

    def test_setup_script_syntax_and_install(self):
        syntax = subprocess.run(
            ["bash", "-n", str(SETUP_SCRIPT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, msg=syntax.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            # Test copy install into a bin dir containing spaces
            bin_dir = Path(tmp) / "local bin"
            res = subprocess.run(
                [str(SETUP_SCRIPT), "--bin-dir", str(bin_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            installed = bin_dir / "mm"
            self.assertTrue(installed.is_file())
            self.assertFalse(installed.is_symlink())
            self.assertTrue(bool(installed.stat().st_mode & stat.S_IXUSR))

            # Verify installed binary honors MODELMANAGE_CONF
            isolated_home = Path(tmp) / "home"
            isolated_home.mkdir()
            ws = Path(tmp) / "ws"
            (ws / "models").mkdir(parents=True)
            conf = ws / "mm.conf"
            conf.write_text("root = ./models\n", encoding="utf-8")
            stats = subprocess.run(
                [str(installed), "stats"],
                capture_output=True,
                text=True,
                env={
                    "PATH": "/usr/local/bin:/usr/bin:/bin",
                    "HOME": str(isolated_home),
                    "MODELMANAGE_CONF": str(conf),
                },
                check=False,
            )
            self.assertEqual(stats.returncode, 0, msg=stats.stderr)
            self.assertIn(str(conf.resolve()), stats.stdout)

            # Test --symlink install mode
            sym_bin_dir = Path(tmp) / "sym_bin"
            sym_res = subprocess.run(
                [str(SETUP_SCRIPT), "--bin-dir", str(sym_bin_dir), "--symlink"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(sym_res.returncode, 0, msg=sym_res.stderr)
            sym_installed = sym_bin_dir / "mm"
            self.assertTrue(sym_installed.is_symlink())
            self.assertEqual(sym_installed.resolve(), (REPO_ROOT / "dist" / "mm").resolve())

            # Unknown option exits with status 2
            bad = subprocess.run(
                [str(SETUP_SCRIPT), "--bogus-option"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
