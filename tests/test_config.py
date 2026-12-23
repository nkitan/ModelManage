"""Tests for mm.conf loading, priority order, and path resolution."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from modelmanage.cli import main
from modelmanage.config import (
    WorkspaceConfig,
    default_config_paths,
    parse_config_file,
)
from modelmanage.generator import generate_dw_file


class ConfigFileTests(unittest.TestCase):
    def test_default_config_paths_priority_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            fake_cwd = Path(tmp) / "mount" / "models"
            fake_exe = Path(tmp) / "mount" / "model-tools" / "ModelManage" / "dist" / "mm"
            fake_home.mkdir()
            fake_cwd.mkdir(parents=True)
            fake_exe.parent.mkdir(parents=True)
            fake_exe.write_text("", encoding="utf-8")

            with mock.patch("pathlib.Path.home", return_value=fake_home):
                paths = default_config_paths(cwd=fake_cwd, executable_path=fake_exe)

            self.assertEqual(
                paths,
                [
                    fake_home / ".config" / "mm" / "mm.conf",
                    (Path(tmp) / "mount" / "mm.conf").resolve(),
                    (Path(tmp) / "mount" / "model-tools" / "ModelManage" / "mm.conf").resolve(),
                ],
            )

    def test_default_config_paths_ignore_accidental_parent_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fake_home = base / "home"
            fake_home.mkdir()
            home_conf = fake_home / ".config" / "mm" / "mm.conf"

            # CWD ~/.config/mm must not make ~/.config/mm/mm.conf appear twice via ../
            # Executable ~/.local/bin/mm must not guess ~/.local/mm.conf.
            accidental_cwd = fake_home / ".config" / "mm"
            accidental_cwd.mkdir(parents=True)
            accidental_exe = fake_home / ".local" / "bin" / "mm"
            accidental_exe.parent.mkdir(parents=True)
            accidental_exe.write_text("", encoding="utf-8")

            with mock.patch("pathlib.Path.home", return_value=fake_home):
                paths = default_config_paths(
                    cwd=accidental_cwd,
                    executable_path=accidental_exe,
                )
            self.assertEqual(paths, [home_conf])

            # A dist/ executable that is not named mm must not add <repo>/mm.conf.
            repo = base / "repo"
            dist_dir = repo / "dist"
            dist_dir.mkdir(parents=True)
            other_tool = dist_dir / "other"
            other_tool.write_text("", encoding="utf-8")
            models_cwd = base / "drive" / "models"
            models_cwd.mkdir(parents=True)
            with mock.patch("pathlib.Path.home", return_value=fake_home):
                paths = default_config_paths(
                    cwd=models_cwd,
                    executable_path=other_tool,
                )
            self.assertEqual(
                paths,
                [home_conf, (base / "drive" / "mm.conf").resolve()],
            )

    def test_priority_layering_and_relative_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "ext_drive"
            mount.mkdir()
            # Priority 2: ../mm.conf on external drive with portable relative paths
            p2_conf = mount / "mm.conf"
            p2_conf.write_text(
                "# Portable drive config\n"
                "root = ./models\n"
                "datasets_dir = ./datasets\n"
                "dws_dir = ./scripts/dws\n"
                "ts_dir = ./scripts/dws/ts\n"
                "all_dir = ./models/all\n"
                "\n"
                "[categories]\n"
                "video = ./fast/video\n"
                "image = ./models/image\n",
                encoding="utf-8",
            )

            # Priority 1: ~/.config/mm/mm.conf overrides root and video category only
            p1_dir = Path(tmp) / "home" / ".config" / "mm"
            p1_dir.mkdir(parents=True)
            p1_conf = p1_dir / "mm.conf"
            custom_root = Path(tmp) / "override_models"
            custom_video = Path(tmp) / "nvme_video"
            p1_conf.write_text(
                f"models_root = '{custom_root}'\n"
                "\n"
                "[categories]\n"
                f'video = "{custom_video}"\n',
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {}, clear=False):
                for var in (
                    "MODELMANAGE_ROOT",
                    "MODELMANAGE_DWS_DIR",
                    "MODELMANAGE_TS_DIR",
                    "MODELMANAGE_ALL_DIR",
                    "MODELMANAGE_DATASETS_DIR",
                ):
                    os.environ.pop(var, None)

                cfg = WorkspaceConfig.resolve(config_paths=[p1_conf, p2_conf])

            self.assertEqual(cfg.root, custom_root.resolve())
            self.assertEqual(cfg.datasets_dir, (mount / "datasets").resolve())
            self.assertEqual(cfg.dws_dir, (mount / "scripts" / "dws").resolve())
            self.assertEqual(cfg.ts_dir, (mount / "scripts" / "dws" / "ts").resolve())
            self.assertEqual(cfg.all_dir, (mount / "models" / "all").resolve())
            self.assertEqual(cfg.category_dirs["video"], custom_video.resolve())
            self.assertEqual(cfg.category_dirs["image"], (mount / "models" / "image").resolve())
            self.assertEqual(cfg.config_files, (p1_conf.resolve(), p2_conf.resolve()))

    def test_precedence_cli_over_env_over_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "mm.conf"
            conf_dws = Path(tmp) / "conf_dws"
            env_dws = Path(tmp) / "env_dws"
            cli_dws = Path(tmp) / "cli_dws"
            conf.write_text(f"dws_dir = {conf_dws}\n", encoding="utf-8")

            with mock.patch.dict(os.environ, {"MODELMANAGE_DWS_DIR": str(env_dws)}):
                cfg_env = WorkspaceConfig.resolve(config_paths=[conf])
                self.assertEqual(cfg_env.dws_dir, env_dws.resolve())

                cfg_cli = WorkspaceConfig.resolve(dws_dir=cli_dws, config_paths=[conf])
                self.assertEqual(cfg_cli.dws_dir, cli_dws.resolve())

    def test_model_store_paths_parsing_and_env_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "mm.conf"
            store_a = Path(tmp) / "store_a"
            store_b = Path(tmp) / "store_b"
            conf.write_text(
                f'model_store_paths = ["{store_a}", "./store_b"]\n',
                encoding="utf-8",
            )
            cfg = WorkspaceConfig.resolve(config_paths=[conf])
            self.assertEqual(cfg.model_store_paths, (store_a.resolve(), store_b.resolve()))

            # Environment override (os.pathsep-separated) wins over config.
            env_val = os.pathsep.join([str(store_b), str(store_a), str(store_b)])
            with mock.patch.dict(os.environ, {"MODELMANAGE_MODEL_STORE_PATHS": env_val}):
                cfg_env = WorkspaceConfig.resolve(config_paths=[conf])
            self.assertEqual(cfg_env.model_store_paths, (store_b.resolve(), store_a.resolve()))

            comma_conf = Path(tmp) / "comma.conf"
            comma_conf.write_text(f"model_store_paths = {store_a}, {store_b}\n", encoding="utf-8")
            cfg_comma = WorkspaceConfig.resolve(config_paths=[comma_conf])
            self.assertEqual(cfg_comma.model_store_paths, (store_a.resolve(), store_b.resolve()))

    def test_model_store_paths_dedupe_and_override_layering(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            store_a = base / "store_a"
            store_b = base / "store_b"
            low = base / "low.conf"
            high = base / "high.conf"
            low.write_text(
                f'model_store_paths = ["{store_a}", "{store_b}"]\n',
                encoding="utf-8",
            )
            high.write_text(
                "model_store_paths = [\"./store_a\", \"./store_a\"]\n",
                encoding="utf-8",
            )
            cfg = WorkspaceConfig.resolve(config_paths=[high, low])
            self.assertEqual(cfg.model_store_paths, (store_a.resolve(),))

            # An explicit empty list in a higher-priority file clears lower paths.
            clear = base / "clear.conf"
            clear.write_text("model_store_paths = []\n", encoding="utf-8")
            cfg_clear = WorkspaceConfig.resolve(config_paths=[clear, low])
            self.assertEqual(cfg_clear.model_store_paths, ())

    def test_invalid_model_store_paths_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for content in (
                "model_store_paths = [\"unterminated\"\n",
                "model_store_paths = [1, 2]\n",
                "model_store_paths = [true]\n",
                'model_store_paths = ["ok", ""]\n',
                'model_store_paths = ["ok", 3]\n',
            ):
                conf = Path(tmp) / "bad.conf"
                conf.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError):
                    parse_config_file(conf)

    def test_repo_mm_conf_uses_model_manage_format(self):
        repo_conf = Path(__file__).resolve().parent.parent / "mm.conf"
        parsed = parse_config_file(repo_conf)
        self.assertIn("root", parsed.paths)
        self.assertIn("sync_endpoint", parsed.settings)
        self.assertTrue(parsed.settings["sync_endpoint"])
        self.assertTrue(parsed.settings["system_tag"])
        self.assertIsNotNone(parsed.model_store_paths)
        self.assertGreaterEqual(len(parsed.model_store_paths or ()), 2)

    def test_cli_config_json_exposes_sync_and_model_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "models"
            root.mkdir()
            store = base / "shared-models"
            store.mkdir()
            conf = base / "mm.conf"
            conf.write_text(
                f"root = {root}\n\n"
                "[model_manage]\n"
                "sync_endpoint = http://localhost:9/sync\n"
                "system_tag = testbox\n"
                f'model_store_paths = ["{store}"]\n',
                encoding="utf-8",
            )
            clean_env = {
                k: v for k, v in os.environ.items() if not k.startswith("MODELMANAGE_")
            }
            with mock.patch.dict(os.environ, clean_env, clear=True):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--config", str(conf), "config", "--json"])
                self.assertEqual(rc, 0)
                payload = json.loads(buf.getvalue())
                self.assertEqual(payload["sync_endpoint"], "http://localhost:9/sync")
                self.assertEqual(payload["system_tag"], "testbox")
                self.assertEqual(payload["model_store_paths"], [str(store.resolve())])

                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["--config", str(conf), "config"])
                self.assertEqual(rc, 0)
                text = buf.getvalue()
                self.assertIn("http://localhost:9/sync", text)
                self.assertIn("testbox", text)
                self.assertIn(str(store.resolve()), text)

    def test_invalid_config_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_syntax = Path(tmp) / "bad_syntax.conf"
            bad_syntax.write_text("not_a_key_value_line\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_config_file(bad_syntax)

            unknown_key = Path(tmp) / "unknown_key.conf"
            unknown_key.write_text("dws_dri = /tmp/dws\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_config_file(unknown_key)

            unknown_section = Path(tmp) / "unknown_sec.conf"
            unknown_section.write_text("[other]\nfoo = bar\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_config_file(unknown_section)

            with self.assertRaises(ValueError):
                parse_config_file(Path(tmp))

            with self.assertRaises(FileNotFoundError):
                WorkspaceConfig.resolve(config_file=Path(tmp) / "missing.conf")

    def test_category_dirs_override_in_generated_script_and_cli_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "drive"
            models = mount / "models"
            dws = mount / "custom_dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            fast_video = Path(tmp) / "nvme storage" / "video"

            conf = mount / "mm.conf"
            conf.write_text(
                f"root = {models}\n"
                f"dws_dir = {dws}\n"
                f"ts_dir = {ts}\n"
                "\n"
                "[categories]\n"
                f"video = {fast_video}\n",
                encoding="utf-8",
            )

            t1 = ts / "t1"
            t1.write_text(
                "video:\n"
                "-Wan\n"
                "org/VideoModel\n"
                "org/VideoModel/model-Q8_0.gguf\n",
                encoding="utf-8",
            )

            cfg = WorkspaceConfig.resolve(config_file=conf)
            gen = generate_dw_file(
                t1,
                dws_dir=cfg.dws_dir,
                models_root=cfg.root,
                datasets_root=cfg.datasets_dir,
                category_dirs=cfg.category_dirs,
            )
            assert gen.output_path is not None
            text = gen.output_path.read_text(encoding="utf-8")
            self.assertIn(f"'{fast_video.resolve()}/Wan/videomodel'", text)
            self.assertIn(f"'{fast_video.resolve()}/Wan'", text)

            check = subprocess.run(
                ["bash", "-n", str(gen.output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stderr)

            # Verify CLI --config wires into stats
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--config", str(conf), "stats"])
            self.assertEqual(rc, 0)
            self.assertIn(str(conf.resolve()), buf.getvalue())

    def test_templates_and_relative_to_config_file_not_binary(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "ext_mount"
            repo = mount / "model-tools" / "ModelManage"
            dist_dir = repo / "dist"
            dist_dir.mkdir(parents=True)

            # Config file sits in repo root (../mm.conf relative to dist/mm)
            conf = repo / "mm.conf"
            conf.write_text(
                "root = ../..\n"
                "models_dir = {root}/models\n"
                "datasets_dir = {root}/datasets\n"
                "dws_dir = {models_dir}/dws\n"
                "ts_dir = {dws_dir}/ts\n"
                "all_dir = {models_dir}/all\n"
                "\n"
                "[categories]\n"
                "video = {models_dir}/video\n"
                "local_tool = {config_dir}/dws\n",
                encoding="utf-8",
            )

            with mock.patch.dict(os.environ, {}, clear=False):
                for var in (
                    "MODELMANAGE_ROOT",
                    "MODELMANAGE_DWS_DIR",
                    "MODELMANAGE_TS_DIR",
                    "MODELMANAGE_ALL_DIR",
                    "MODELMANAGE_DATASETS_DIR",
                ):
                    os.environ.pop(var, None)

                cfg = WorkspaceConfig.resolve(config_file=conf)

            # All paths resolve relative to `conf` (repo/), not dist/mm or CWD
            self.assertEqual(cfg.root, (mount / "models").resolve())
            self.assertEqual(cfg.datasets_dir, (mount / "datasets").resolve())
            self.assertEqual(cfg.dws_dir, (mount / "models" / "dws").resolve())
            self.assertEqual(cfg.ts_dir, (mount / "models" / "dws" / "ts").resolve())
            self.assertEqual(cfg.all_dir, (mount / "models" / "all").resolve())
            self.assertEqual(cfg.category_dirs["video"], (mount / "models" / "video").resolve())
            self.assertEqual(cfg.category_dirs["local_tool"], (repo / "dws").resolve())

            # Unknown template variable raises ValueError
            bad_tpl = repo / "bad_tpl.conf"
            bad_tpl.write_text("dws_dir = {nonexistent}/dws\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_config_file(bad_tpl)

    def test_modelmanage_conf_env_var_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "drive"
            mount.mkdir()
            env_conf = mount / "custom.conf"
            env_conf.write_text(
                "root = ./models\n"
                "dws_dir = ./custom_dws\n"
                "datasets_dir = ./datasets\n",
                encoding="utf-8",
            )
            cli_conf = mount / "cli.conf"
            cli_conf.write_text(
                "root = ./cli_models\n",
                encoding="utf-8",
            )
            env_dws_override = Path(tmp) / "env_dws_override"

            with mock.patch.dict(os.environ, {"MODELMANAGE_CONF": str(env_conf)}, clear=False):
                for var in (
                    "MODELMANAGE_ROOT",
                    "MODELMANAGE_DWS_DIR",
                    "MODELMANAGE_TS_DIR",
                    "MODELMANAGE_ALL_DIR",
                    "MODELMANAGE_DATASETS_DIR",
                ):
                    os.environ.pop(var, None)

                # MODELMANAGE_CONF is honored by WorkspaceConfig.resolve
                cfg = WorkspaceConfig.resolve()
                self.assertEqual(cfg.root, (mount / "models").resolve())
                self.assertEqual(cfg.dws_dir, (mount / "custom_dws").resolve())
                self.assertEqual(cfg.datasets_dir, (mount / "datasets").resolve())
                self.assertEqual(cfg.config_files, (env_conf.resolve(),))

                # MODELMANAGE_DWS_DIR still overrides dws_dir from MODELMANAGE_CONF
                os.environ["MODELMANAGE_DWS_DIR"] = str(env_dws_override)
                cfg_override = WorkspaceConfig.resolve()
                self.assertEqual(cfg_override.root, (mount / "models").resolve())
                self.assertEqual(cfg_override.dws_dir, env_dws_override.resolve())
                os.environ.pop("MODELMANAGE_DWS_DIR", None)

                # Explicit --config / config_file overrides MODELMANAGE_CONF
                cfg_cli = WorkspaceConfig.resolve(config_file=cli_conf)
                self.assertEqual(cfg_cli.root, (mount / "cli_models").resolve())
                self.assertEqual(cfg_cli.config_files, (cli_conf.resolve(),))

                # End-to-end CLI honors MODELMANAGE_CONF
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc = main(["stats"])
                self.assertEqual(rc, 0)
                self.assertIn(str(env_conf.resolve()), buf.getvalue())

    def test_modelmanage_conf_edge_cases(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does_not_exist.conf"
            with mock.patch.dict(os.environ, {"MODELMANAGE_CONF": str(missing)}, clear=False):
                with self.assertRaises(FileNotFoundError) as ctx:
                    WorkspaceConfig.resolve()
                self.assertIn("MODELMANAGE_CONF", str(ctx.exception))

            # Directory path in MODELMANAGE_CONF raises ValueError
            with mock.patch.dict(os.environ, {"MODELMANAGE_CONF": tmp}, clear=False):
                with self.assertRaises(ValueError):
                    WorkspaceConfig.resolve()

            # Empty / whitespace-only MODELMANAGE_CONF is ignored
            with mock.patch.dict(os.environ, {"MODELMANAGE_CONF": "   "}, clear=False):
                with mock.patch("modelmanage.config.default_config_paths", return_value=[]):
                    cfg = WorkspaceConfig.resolve()
                    self.assertEqual(cfg.config_files, ())

    def test_editor_configuration_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            low_conf = base / "low.conf"
            high_conf = base / "high.conf"
            low_conf.write_text("default_editor = nano\n", encoding="utf-8")
            high_conf.write_text('editor = "code --wait"\n', encoding="utf-8")

            # Default without config or env is nvim
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("MODELMANAGE_EDITOR", None)
                cfg_default = WorkspaceConfig.resolve(config_paths=[])
                self.assertEqual(cfg_default.editor, "nvim")

                # Single config file using alias `default_editor`
                cfg_low = WorkspaceConfig.resolve(config_paths=[low_conf])
                self.assertEqual(cfg_low.editor, "nano")

                # Higher-priority config file overrides lower-priority editor
                cfg_layered = WorkspaceConfig.resolve(config_paths=[high_conf, low_conf])
                self.assertEqual(cfg_layered.editor, "code --wait")

            # MODELMANAGE_EDITOR overrides mm.conf
            with mock.patch.dict(os.environ, {"MODELMANAGE_EDITOR": "vim"}, clear=False):
                cfg_env = WorkspaceConfig.resolve(config_paths=[high_conf])
                self.assertEqual(cfg_env.editor, "vim")

                # Explicit argument overrides env and mm.conf
                cfg_explicit = WorkspaceConfig.resolve(
                    config_paths=[high_conf], editor="hx"
                )
                self.assertEqual(cfg_explicit.editor, "hx")


if __name__ == "__main__":
    unittest.main()
