"""End-to-end CLI tests."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from modelmanage.cli import _open_in_editor, _resolve_editor, main
from modelmanage.config import WorkspaceConfig


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        # Isolate CLI tests from any host ~/.config/mm/mm.conf or MODELMANAGE_* env vars.
        patch_conf = mock.patch("modelmanage.config.default_config_paths", return_value=[])
        patch_conf.start()
        self.addCleanup(patch_conf.stop)

        clean_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("MODELMANAGE_")
        }
        patch_env = mock.patch.dict(os.environ, clean_env, clear=True)
        patch_env.start()
        self.addCleanup(patch_env.stop)

    def test_end_to_end_t_new_generate_link_cleanup_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dws = root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            (ts / "t20").write_text("text:\nunsloth/Foo-GGUF/Foo-Q8_0.gguf\n", encoding="utf-8")
            (dws / "dw23.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")

            # 1. Create blank t21 without launching an interactive editor
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "t", "new", "--no-edit"])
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

    def test_new_t_opens_editor_by_default_and_supports_no_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ts = root / "dws" / "ts"
            ts.mkdir(parents=True)

            # Default `new-t` creates t1 and opens it with default editor ("nvim")
            with mock.patch("modelmanage.cli._open_in_editor", return_value=True) as mock_open:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--root", str(root), "new-t"])
            self.assertEqual(rc, 0)
            self.assertTrue((ts / "t1").is_file())
            mock_open.assert_called_once_with((ts / "t1").resolve(), preferred_editor="nvim")

            # Default `t new` creates t2 and opens it in editor
            with mock.patch("modelmanage.cli._open_in_editor", return_value=True) as mock_open:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--root", str(root), "t", "new"])
            self.assertEqual(rc, 0)
            self.assertTrue((ts / "t2").is_file())
            mock_open.assert_called_once_with((ts / "t2").resolve(), preferred_editor="nvim")

            # `--no-edit` skips opening the editor
            with mock.patch("modelmanage.cli._open_in_editor", return_value=True) as mock_open:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--root", str(root), "new-t", "--no-edit"])
            self.assertEqual(rc, 0)
            self.assertTrue((ts / "t3").is_file())
            mock_open.assert_not_called()

            # Explicit `-e` / `--edit` and mm.conf `editor` setting are honored
            conf = root / "mm.conf"
            conf.write_text(f"root = {root}\neditor = vim\n", encoding="utf-8")
            with mock.patch("modelmanage.cli._open_in_editor", return_value=True) as mock_open:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--config", str(conf), "new-t", "--edit"])
            self.assertEqual(rc, 0)
            self.assertTrue((ts / "t4").is_file())
            mock_open.assert_called_once_with((ts / "t4").resolve(), preferred_editor="vim")

    def test_resolve_editor_priority_and_fallbacks(self):
        # 0. Configured preferred editor wins over $VISUAL/$EDITOR
        with (
            mock.patch.dict(os.environ, {"VISUAL": "code --wait", "EDITOR": "nano"}, clear=False),
            mock.patch("shutil.which", side_effect=lambda name: f"/usr/bin/{name}"),
        ):
            self.assertEqual(_resolve_editor("nvim"), ["nvim"])

        # 1. Missing preferred editor falls back to $VISUAL -> $EDITOR -> nvim/vim/nano
        with (
            mock.patch.dict(os.environ, {"VISUAL": "code --wait", "EDITOR": "vim"}, clear=False),
            mock.patch(
                "shutil.which",
                side_effect=lambda name: f"/usr/bin/{name}" if name != "missing-ed" else None,
            ),
        ):
            self.assertEqual(_resolve_editor("missing-ed"), ["code", "--wait"])
            self.assertEqual(_resolve_editor(), ["code", "--wait"])

        # 2. Unset $VISUAL/$EDITOR -> nvim -> vim -> nano
        env_no_editor = {k: v for k, v in os.environ.items() if k not in {"VISUAL", "EDITOR"}}
        with (
            mock.patch.dict(os.environ, env_no_editor, clear=True),
            mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/nvim" if name == "nvim" else None),
        ):
            self.assertEqual(_resolve_editor(), ["nvim"])

        with (
            mock.patch.dict(os.environ, env_no_editor, clear=True),
            mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/vim" if name == "vim" else None),
        ):
            self.assertEqual(_resolve_editor(), ["vim"])

        with (
            mock.patch.dict(os.environ, env_no_editor, clear=True),
            mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/nano" if name == "nano" else None),
        ):
            self.assertEqual(_resolve_editor(), ["nano"])

        # 3. Missing/nonexistent $EDITOR falls back to nvim/vim/nano
        with (
            mock.patch.dict(os.environ, {"EDITOR": "nonexistent_editor"}, clear=False),
            mock.patch("shutil.which", side_effect=lambda name: "/usr/bin/vim" if name == "vim" else None),
        ):
            self.assertEqual(_resolve_editor(), ["vim"])

        # 4. No editor available at all -> returns None and _open_in_editor warns cleanly
        with (
            mock.patch.dict(os.environ, env_no_editor, clear=True),
            mock.patch("shutil.which", return_value=None),
        ):
            self.assertIsNone(_resolve_editor())
            err = io.StringIO()
            with redirect_stderr(err):
                opened = _open_in_editor(Path("/tmp/t99"), preferred_editor="nvim")
            self.assertFalse(opened)
            self.assertIn("No editor found", err.getvalue())

        # 5. OSError launching editor warns cleanly instead of raising
        with (
            mock.patch("modelmanage.cli._resolve_editor", return_value=["nvim"]),
            mock.patch("subprocess.run", side_effect=OSError("exec failed")),
        ):
            err = io.StringIO()
            with redirect_stderr(err):
                opened = _open_in_editor(Path("/tmp/t99"))
            self.assertFalse(opened)
            self.assertIn("Failed to launch editor", err.getvalue())

    def test_gen_dry_run_and_t_show_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "ext"
            root = mount / "models"
            dws = root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            (ts / "t1").write_text(
                "image/demo:\n"
                "https://huggingface.co/org/repo/resolve/main/vae.safetensors\n"
                "-loras\n"
                "https://huggingface.co/org/repo/resolve/main/my_lora.safetensors\n"
                "\n"
                "datasets:\n"
                "org/my-dataset\n"
                "invalid_single_token\n",
                encoding="utf-8",
            )

            # `gen --dry-run` renders tree + warnings and writes NO dw*.sh file
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "gen", "t1", "--dry-run"])
            self.assertEqual(rc, 0)
            out = buf.getvalue()
            self.assertIn("[DRY-RUN]", out)
            self.assertIn("image/", out)
            self.assertIn("demo/", out)
            self.assertIn("loras/", out)
            self.assertIn("my_lora.safetensors", out)
            self.assertIn("vae.safetensors", out)
            self.assertIn("my-dataset/  [hf dataset: org/my-dataset]", out)
            self.assertIn("Manifest warnings:", out)
            self.assertEqual(list(dws.glob("dw*.sh")), [])

            # `t show --tree` also renders the folder structure
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(root), "t", "show", "t1", "--tree"])
            self.assertEqual(rc, 0)
            tree_out = buf.getvalue()
            self.assertIn("loras/", tree_out)
            self.assertIn("my_lora.safetensors", tree_out)


if __name__ == "__main__":
    unittest.main()
