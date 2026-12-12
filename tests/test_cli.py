"""End-to-end CLI tests."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from modelmanage.cli import main
from modelmanage.config import WorkspaceConfig


class CliTests(unittest.TestCase):
    def test_end_to_end_t_new_generate_link_cleanup_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dws = root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            (ts / "t20").write_text("text:\nunsloth/Foo-GGUF/Foo-Q8_0.gguf\n", encoding="utf-8")
            (dws / "dw23.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")

            # 1. Create blank t21
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "t", "new"])
            self.assertEqual(rc, 0)
            self.assertTrue((ts / "t21").is_file())
            self.assertEqual((ts / "t21").read_text(encoding="utf-8"), "")

            # 2. Generate dw24.sh from t20
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "dw", "generate", "t20"])
            self.assertEqual(rc, 0)
            self.assertTrue((dws / "dw24.sh").is_file())

            # 3. Validate t20
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "t", "validate", "t20"])
            self.assertEqual(rc, 0)

            # 4. Link models
            (root / "text").mkdir()
            (root / "text" / "demo.gguf").write_bytes(b"GGUF")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "link"])
            self.assertEqual(rc, 0)
            self.assertTrue((root / "all" / "demo.gguf").is_symlink())

            # 5. Cleanup dry-run
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "cleanup", "--all"])
            self.assertEqual(rc, 0)

            # 6. Stats
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "stats"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("next: t22", out)
            self.assertIn("next: dw25.sh", out)

    def test_workspace_config_resolves_sibling_datasets_for_any_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "arbitrary_mount"
            models_dir = mount / "models"
            models_dir.mkdir(parents=True)

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("MODELMANAGE_DATASETS_DIR", None)
                cfg = WorkspaceConfig.resolve(root=models_dir)
                self.assertEqual(cfg.root, models_dir.resolve())
                self.assertEqual(cfg.datasets_dir, (mount / "datasets").resolve())

            custom_ds = Path(tmp) / "other_datasets"
            with mock.patch.dict(os.environ, {"MODELMANAGE_DATASETS_DIR": str(custom_ds)}):
                cfg_env = WorkspaceConfig.resolve(root=models_dir)
                self.assertEqual(cfg_env.datasets_dir, custom_ds.resolve())

            cli_ds = Path(tmp) / "cli_datasets"
            with mock.patch.dict(os.environ, {"MODELMANAGE_DATASETS_DIR": str(custom_ds)}):
                cfg_cli = WorkspaceConfig.resolve(root=models_dir, datasets_dir=cli_ds)
                self.assertEqual(cfg_cli.datasets_dir, cli_ds.resolve())

    def test_cli_datasets_generate_stats_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "ext_disk"
            models_root = mount / "models"
            datasets_root = mount / "datasets"
            dws = models_root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)

            (ts / "t1").write_text(
                "datasets:\nHuggingFaceFW/fineweb\n",
                encoding="utf-8",
            )

            # Generate dw1.sh and verify sibling datasets root is reported
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(models_root), "dw", "generate", "t1"])
            self.assertEqual(rc, 0)
            self.assertIn(str(datasets_root.resolve()), buf.getvalue())
            script_text = (dws / "dw1.sh").read_text(encoding="utf-8")
            self.assertIn("--repo-type dataset HuggingFaceFW/fineweb", script_text)

            # Populate datasets dir with a real dataset (no model weights!) and a partial file
            ds_repo = datasets_root / "fineweb"
            ds_repo.mkdir(parents=True)
            (ds_repo / "train.parquet").write_bytes(b"PAR1DATA")
            partial = ds_repo / "train.parquet.aria2"
            partial.write_bytes(b"partial")

            # Stats should show datasets count and size
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(models_root), "stats"])
            self.assertEqual(rc, 0)
            stats_out = buf.getvalue()
            self.assertIn(str(datasets_root.resolve()), stats_out)
            self.assertIn("2 files", stats_out)

            # Cleanup --all --apply should remove the .aria2 partial file in datasets
            # but MUST NOT delete the dataset repo as a weightless model repo
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(models_root), "cleanup", "--all", "--apply"])
            self.assertEqual(rc, 0)
            self.assertFalse(partial.exists())
            self.assertTrue((ds_repo / "train.parquet").is_file())


if __name__ == "__main__":
    unittest.main()
