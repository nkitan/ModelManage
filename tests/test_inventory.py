"""Tests for ls, find, info, du, rm, mv, doctor, and config commands."""

from __future__ import annotations

import io
import json
import os
import struct
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from modelmanage.cli import main
from modelmanage.config import WorkspaceConfig
from modelmanage.dedupe import GGUF_ARRAY, GGUF_STRING, GGUF_UINT32
from modelmanage.doctor import run_doctor
from modelmanage.inspect_model import inspect_path
from modelmanage.inventory import (
    detect_quant_tag,
    execute_move,
    execute_remove,
    find_models,
    parse_size,
    plan_move,
    plan_remove,
    scan_model_dirs,
    scan_models,
)


def _write_gguf_string(buf: bytearray, text: str) -> None:
    raw = text.encode("utf-8")
    buf.extend(struct.pack("<Q", len(raw)))
    buf.extend(raw)


def _make_synthetic_gguf(path: Path, *, arch: str = "llama", name: str = "Test-Llama-8B") -> None:
    """Write a minimal valid GGUF v3 file with metadata and a token array."""
    buf = bytearray()
    buf.extend(b"GGUF")
    buf.extend(struct.pack("<I", 3))  # version 3
    buf.extend(struct.pack("<Q", 0))  # tensor_count = 0
    buf.extend(struct.pack("<Q", 6))  # kv_count = 6

    # 1. general.architecture
    _write_gguf_string(buf, "general.architecture")
    buf.extend(struct.pack("<I", GGUF_STRING))
    _write_gguf_string(buf, arch)

    # 2. general.name
    _write_gguf_string(buf, "general.name")
    buf.extend(struct.pack("<I", GGUF_STRING))
    _write_gguf_string(buf, name)

    # 3. general.file_type = 15 (MOSTLY_Q4_K_M)
    _write_gguf_string(buf, "general.file_type")
    buf.extend(struct.pack("<I", GGUF_UINT32))
    buf.extend(struct.pack("<I", 15))

    # 4. <arch>.context_length = 8192
    _write_gguf_string(buf, f"{arch}.context_length")
    buf.extend(struct.pack("<I", GGUF_UINT32))
    buf.extend(struct.pack("<I", 8192))

    # 5. <arch>.block_count = 32
    _write_gguf_string(buf, f"{arch}.block_count")
    buf.extend(struct.pack("<I", GGUF_UINT32))
    buf.extend(struct.pack("<I", 32))

    # 6. tokenizer.ggml.tokens array (3 tokens)
    _write_gguf_string(buf, "tokenizer.ggml.tokens")
    buf.extend(struct.pack("<I", GGUF_ARRAY))
    buf.extend(struct.pack("<I", GGUF_STRING))
    buf.extend(struct.pack("<Q", 3))
    for tok in ("<s>", "hello", "</s>"):
        _write_gguf_string(buf, tok)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buf))


def _make_synthetic_safetensors(path: Path) -> None:
    """Write a minimal valid safetensors file."""
    header = {
        "__metadata__": {"format": "pt", "source": "unit-test"},
        "weight_a": {"dtype": "BF16", "shape": [4, 8], "data_offsets": [0, 64]},
        "weight_b": {"dtype": "F32", "shape": [16], "data_offsets": [64, 128]},
    }
    raw_header = json.dumps(header).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack("<Q", len(raw_header)) + raw_header + b"\x00" * 128)


class InventoryAndCommandsTests(unittest.TestCase):
    def setUp(self) -> None:
        # Isolate CLI tests from host MODELMANAGE_* env vars / ~/.config/mm/mm.conf,
        # mirroring CliTests (a leaked MODELMANAGE_CONF pointing at a missing file
        # otherwise makes every main() call fail).
        patch_conf = mock.patch("modelmanage.config.default_config_paths", return_value=[])
        patch_conf.start()
        self.addCleanup(patch_conf.stop)

        clean_env = {
            k: v for k, v in os.environ.items() if not k.startswith("MODELMANAGE_")
        }
        patch_env = mock.patch.dict(os.environ, clean_env, clear=True)
        patch_env.start()
        self.addCleanup(patch_env.stop)

    def _build_workspace(self, tmp: str) -> WorkspaceConfig:
        root = Path(tmp) / "models"
        datasets = Path(tmp) / "datasets"
        (root / "text" / "qwen3").mkdir(parents=True)
        (root / "image" / "flux").mkdir(parents=True)
        (root / "video").mkdir(parents=True)
        (root / "all").mkdir(parents=True)
        (datasets / "nlp").mkdir(parents=True)

        m1 = root / "text" / "qwen3" / "Qwen3-8B-Q4_K_M.gguf"
        _make_synthetic_gguf(m1, arch="qwen3", name="Qwen3-8B")

        m2 = root / "text" / "qwen3" / "Qwen3-8B-Q8_0.gguf"
        m2.write_bytes(b"x" * 4096)

        m3 = root / "image" / "flux" / "flux-dev-FP8.safetensors"
        _make_synthetic_safetensors(m3)

        (root / "image" / "flux" / "config.json").write_text(
            json.dumps(
                {
                    "model_type": "flux",
                    "architectures": ["FluxTransformer2DModel"],
                    "hidden_size": 3072,
                    "num_hidden_layers": 19,
                    "torch_dtype": "bfloat16",
                }
            ),
            encoding="utf-8",
        )

        # Dataset file
        (datasets / "nlp" / "train.parquet").write_bytes(b"p" * 2048)

        # Symlink in all/
        (root / "all" / m1.name).symlink_to(m1)
        (root / "all" / m2.name).symlink_to(m2)

        return WorkspaceConfig.resolve(root=root, datasets_dir=datasets, config_paths=[])

    def test_parse_size_and_quant_detection(self):
        self.assertEqual(parse_size("512"), 512)
        self.assertEqual(parse_size("1K"), 1024)
        self.assertEqual(parse_size("2.5M"), int(2.5 * 1024**2))
        self.assertEqual(parse_size("4GB"), 4 * 1024**3)
        with self.assertRaises(ValueError):
            parse_size("not-a-size")

        self.assertEqual(detect_quant_tag("Qwen3-8B-Q4_K_M.gguf"), "Q4_K_M")
        self.assertEqual(detect_quant_tag("DeepSeek-UD-IQ4_XS.gguf"), "UD-IQ4_XS")
        self.assertEqual(detect_quant_tag("flux-dev-FP8.safetensors"), "FP8")
        self.assertEqual(detect_quant_tag("plain-weights.bin"), "-")

    def test_ls_find_and_du_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_workspace(tmp)

            models = scan_models(cfg, sort_by="size")
            self.assertEqual(len(models), 3)
            self.assertEqual(models[0].path.name, "Qwen3-8B-Q8_0.gguf")

            # Filter by category and extension
            img_models = scan_models(cfg, category="image", extensions=["safetensors"])
            self.assertEqual([m.path.name for m in img_models], ["flux-dev-FP8.safetensors"])

            # Include datasets
            with_ds = scan_models(cfg, include_datasets=True)
            self.assertEqual(len(with_ds), 4)

            # Directories mode
            dirs = scan_model_dirs(cfg)
            self.assertEqual({d.rel_path for d in dirs}, {"qwen3", "flux"})

            # Find by substring and glob
            qwen_hits = find_models(cfg, "qwen3")
            self.assertEqual(len(qwen_hits), 2)
            glob_hits = find_models(cfg, "*Q8_0*")
            self.assertEqual([h.path.name for h in glob_hits], ["Qwen3-8B-Q8_0.gguf"])

            with self.assertRaises(ValueError):
                find_models(cfg, "   ")

            # CLI `ls --json`, `ls --dirs`, `ls --paths`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "ls", "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(len(parsed), 3)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "ls", "--dirs", "--sort", "size"])
            self.assertEqual(rc, 0)
            self.assertIn("qwen3", buf.getvalue())

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "find", "flux", "--paths"])
            self.assertEqual(rc, 0)
            self.assertIn("flux-dev-FP8.safetensors", buf.getvalue().strip())

            # CLI `du` and `du --files --json`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "du", "--files", "--json"])
            self.assertEqual(rc, 0)
            du_data = json.loads(buf.getvalue())
            self.assertEqual(len(du_data["items"]), 3)
            self.assertGreaterEqual(len(du_data["mounts"]), 1)

    def test_info_gguf_safetensors_directory_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_workspace(tmp)

            # GGUF inspection
            gguf_path = cfg.root / "text" / "qwen3" / "Qwen3-8B-Q4_K_M.gguf"
            g_info = inspect_path(gguf_path)
            self.assertEqual(g_info.kind, "gguf")
            self.assertEqual(g_info.summary["architecture"], "qwen3")
            self.assertEqual(g_info.summary["file_type"], "MOSTLY_Q4_K_M")
            self.assertEqual(g_info.summary["context_length"], 8192)
            self.assertEqual(g_info.summary["layers"], 32)
            self.assertEqual(g_info.summary["vocab_size"], 3)

            # Safetensors inspection
            st_path = cfg.root / "image" / "flux" / "flux-dev-FP8.safetensors"
            s_info = inspect_path(st_path)
            self.assertEqual(s_info.kind, "safetensors")
            self.assertEqual(s_info.summary["tensors"], 2)
            self.assertEqual(s_info.summary["parameters"], 4 * 8 + 16)
            self.assertIn("BF16 (1)", s_info.summary["dtypes"])
            self.assertEqual(s_info.metadata["format"], "pt")

            # Directory inspection
            d_info = inspect_path(cfg.root / "image" / "flux")
            self.assertEqual(d_info.kind, "directory")
            self.assertEqual(d_info.summary["model_type"], "flux")
            self.assertEqual(d_info.summary["safetensors_files"], 1)

            # CLI `info` by filename (resolved via workspace)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "info", "Qwen3-8B-Q4_K_M.gguf", "--all-kv"])
            self.assertEqual(rc, 0)
            self.assertIn("MOSTLY_Q4_K_M", buf.getvalue())
            self.assertIn("qwen3.context_length = 8192", buf.getvalue())

            # Corrupt GGUF and truncated safetensors raise ValueError
            bad_gguf = cfg.root / "text" / "corrupt.gguf"
            bad_gguf.write_bytes(b"NOPE12345678")
            with self.assertRaises(ValueError):
                inspect_path(bad_gguf)

            bad_st = cfg.root / "image" / "truncated.safetensors"
            bad_st.write_bytes(b"\x01\x02")
            with self.assertRaises(ValueError):
                inspect_path(bad_st)

    def test_rm_dry_run_apply_and_protected_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_workspace(tmp)
            target = cfg.root / "text" / "qwen3" / "Qwen3-8B-Q8_0.gguf"
            link = cfg.all_dir / target.name
            self.assertTrue(target.exists())
            self.assertTrue(link.is_symlink())

            # Dry-run leaves file and symlink intact
            plan = plan_remove(cfg, ["Qwen3-8B-Q8_0.gguf"])
            self.assertEqual(len(plan.targets), 1)
            self.assertEqual(plan.total_links, 1)
            removed, pruned, freed, errors = execute_remove(plan, apply=False)
            self.assertEqual((removed, pruned, freed, errors), (0, 0, 0, []))
            self.assertTrue(target.exists())
            self.assertTrue(link.is_symlink())

            # Apply removes file and prunes affected symlink
            removed, pruned, freed, errors = execute_remove(plan, apply=True)
            self.assertEqual(removed, 1)
            self.assertEqual(pruned, 1)
            self.assertEqual(freed, 4096)
            self.assertEqual(errors, [])
            self.assertFalse(target.exists())
            self.assertFalse(link.is_symlink())

            # Refuses to remove protected workspace paths
            with self.assertRaises(ValueError):
                plan_remove(cfg, [str(cfg.root)])
            with self.assertRaises(ValueError):
                plan_remove(cfg, [str(cfg.all_dir)])

    def test_mv_dry_run_apply_and_relink(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_workspace(tmp)
            src = cfg.root / "text" / "qwen3" / "Qwen3-8B-Q4_K_M.gguf"
            link = cfg.all_dir / src.name
            self.assertEqual(link.resolve(), src.resolve())

            # Plan moving model into `video` category
            plan = plan_move(cfg, "Qwen3-8B-Q4_K_M.gguf", "video")
            expected_dest = (cfg.root / "video" / src.name).resolve()
            self.assertEqual(plan.destination, expected_dest)
            self.assertEqual(len(plan.affected_links), 1)

            # Dry-run does nothing
            moved, updated, errors = execute_move(plan, apply=False)
            self.assertFalse(moved)
            self.assertTrue(src.exists())

            # Apply moves file and updates symlink in all/
            moved, updated, errors = execute_move(plan, apply=True)
            self.assertTrue(moved)
            self.assertEqual(updated, 1)
            self.assertEqual(errors, [])
            self.assertFalse(src.exists())
            self.assertTrue(expected_dest.exists())
            self.assertEqual(link.resolve(), expected_dest)

            # Refuses moving directory into itself
            with self.assertRaises(ValueError):
                plan_move(cfg, str(cfg.root / "image" / "flux"), str(cfg.root / "image" / "flux" / "sub"))

    def test_model_store_paths_scan_category_flat_and_symlink_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "models"
            category = root / "text"
            category.mkdir(parents=True)
            (category / "Root-Model-Q4_K_M.gguf").write_bytes(b"R" * 8)
            # Symlinks inside normal categories remain excluded (e.g. dedupe links).
            (category / "Alias-Model-Q8_0.gguf").symlink_to(
                category / "Root-Model-Q4_K_M.gguf"
            )

            parent_store = base / "shared" / "models"
            (parent_store / "audio").mkdir(parents=True)
            (parent_store / "audio" / "Whisper-7B.safetensors").write_bytes(b"W" * 12)
            (parent_store / "all").mkdir()
            (parent_store / "all" / "ignored.gguf").write_bytes(b"I" * 4)

            flat_store = base / "flat"
            flat_store.mkdir()
            (flat_store / "Vision-8B-Q5_K_M.gguf").write_bytes(b"V" * 10)

            canonical = base / "canonical-models"
            canonical.mkdir()
            target = canonical / "Linked-30B-Q8_0.gguf"
            target.write_bytes(b"L" * 14)
            symlink_store = base / "localllms-all"
            symlink_store.mkdir()
            (symlink_store / target.name).symlink_to(target)
            (symlink_store / "broken.gguf").symlink_to(canonical / "missing.gguf")

            missing_store = base / "missing"
            conf = base / "mm.conf"
            stores = [
                str(parent_store),
                str(flat_store),
                str(symlink_store),
                str(missing_store),
                str(flat_store),
            ]
            conf.write_text(
                f"root = {root}\n"
                f"model_store_paths = {json.dumps(stores)}\n",
                encoding="utf-8",
            )
            cfg = WorkspaceConfig.resolve(config_paths=[conf])
            entries = scan_models(cfg)
            names = sorted(entry.path.name for entry in entries)
            self.assertEqual(
                names,
                [
                    "Linked-30B-Q8_0.gguf",
                    "Root-Model-Q4_K_M.gguf",
                    "Vision-8B-Q5_K_M.gguf",
                    "Whisper-7B.safetensors",
                ],
            )
            by_name = {entry.path.name: entry for entry in entries}
            self.assertEqual(by_name["Vision-8B-Q5_K_M.gguf"].category, "flat")
            self.assertEqual(by_name["Vision-8B-Q5_K_M.gguf"].rel_path, "Vision-8B-Q5_K_M.gguf")
            self.assertEqual(by_name["Whisper-7B.safetensors"].category, "audio")
            self.assertEqual(by_name["Linked-30B-Q8_0.gguf"].category, "localllms-all")
            self.assertEqual(by_name["Linked-30B-Q8_0.gguf"].size_bytes, 14)
            self.assertNotIn("Alias-Model-Q8_0.gguf", by_name)

            # Category filtering and dirs aggregation work across stores too.
            only_flat = scan_models(cfg, category="flat")
            self.assertEqual([e.path.name for e in only_flat], ["Vision-8B-Q5_K_M.gguf"])
            dirs = scan_model_dirs(cfg, category="flat")
            self.assertEqual(len(dirs), 1)
            self.assertEqual(dirs[0].weight_files, 1)
            self.assertEqual(dirs[0].total_bytes, 10)

    def test_doctor_reports_sync_and_model_store_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "models"
            root.mkdir()
            store = base / "store"
            store.mkdir()
            missing = base / "missing"
            conf = base / "mm.conf"
            conf.write_text(
                f"root = {root}\n"
                "[model_manage]\n"
                "sync_endpoint = http://localhost:9/sync\n"
                "system_tag = testbox\n"
                f'model_store_paths = ["{store}", "{missing}"]\n',
                encoding="utf-8",
            )
            cfg = WorkspaceConfig.resolve(config_paths=[conf])
            report = run_doctor(
                cfg,
                which=lambda _name: None,
                tmux_runner=lambda cmd: subprocess.CompletedProcess(cmd, 0, stdout="", stderr=""),
                home=Path(tmp),
            )
            by_name = {c.name: c for c in report.checks}
            self.assertEqual(by_name["sync_endpoint"].status, "ok")
            self.assertEqual(by_name["system_tag"].status, "ok")
            self.assertEqual(by_name[f"model_store_paths: {store.resolve()}"].status, "ok")
            self.assertEqual(by_name[f"model_store_paths: {missing.resolve()}"].status, "warn")

    def test_doctor_and_config_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._build_workspace(tmp)
            # Create one dangling symlink in all/
            (cfg.all_dir / "broken.gguf").symlink_to(cfg.root / "text" / "missing.gguf")

            fake_which = lambda name: f"/usr/bin/{name}" if name in {"bash", "tmux", "git"} else None
            fake_runner = lambda cmd: subprocess.CompletedProcess(
                cmd, 1, stdout="", stderr="no server running on /tmp/tmux-1000/default"
            )

            with mock.patch.dict(os.environ, {"HF_TOKEN": "hf_dummy_token"}, clear=False):
                report = run_doctor(cfg, which=fake_which, tmux_runner=fake_runner, home=Path(tmp))

            by_name = {c.name: c for c in report.checks}
            self.assertEqual(by_name["root"].status, "ok")
            self.assertEqual(by_name["aria2c"].status, "warn")
            self.assertEqual(by_name["hf"].status, "warn")
            self.assertEqual(by_name["HF token"].status, "ok")
            self.assertEqual(by_name["all/ symlinks"].status, "warn")
            self.assertEqual(by_name["tmux sessions"].status, "ok")

            # CLI `config --json`
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "config", "--json"])
            self.assertEqual(rc, 0)
            cfg_json = json.loads(buf.getvalue())
            self.assertEqual(cfg_json["root"], str(cfg.root.resolve()))
            self.assertIn("sync_endpoint", cfg_json)
            self.assertIn("system_tag", cfg_json)
            self.assertEqual(cfg_json["model_store_paths"], [])

            # CLI `rm` dry-run via main()
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--root", str(cfg.root), "rm", "Qwen3-8B-Q8_0.gguf"])
            self.assertEqual(rc, 0)
            self.assertIn("DRY-RUN", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
