"""Tests for `dw<X>.sh` script generation and numbering."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from modelmanage.generator import generate_dw_file, list_dw_files, next_dw_number


class GeneratorTests(unittest.TestCase):
    def test_next_dw_number_scans_multiple_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dws = root / "dws"
            dws.mkdir()
            (dws / "dw.sh").write_text("", encoding="utf-8")
            (dws / "dwn.sh").write_text("", encoding="utf-8")
            (dws / "dw23.sh").write_text("", encoding="utf-8")
            (root / "dw24.sh").write_text("", encoding="utf-8")

            self.assertEqual(next_dw_number(dws), 24)
            self.assertEqual(next_dw_number(dws, root), 25)

    def test_generate_dw_file_auto_numbers_and_is_valid_bash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dws = root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            (dws / "dw2.sh").write_text("", encoding="utf-8")
            (dws / "dw23.sh").write_text("", encoding="utf-8")

            t20 = ts / "t20"
            t20.write_text(
                "image:\n"
                "markldn/Unlimited-SVG-GGUF\n"
                "https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax-Q8_0.gguf\n",
                encoding="utf-8",
            )

            gen = generate_dw_file(t20, dws_dir=dws, models_root=root)
            self.assertIsNotNone(gen.output_path)
            assert gen.output_path is not None
            self.assertEqual(gen.output_path.name, "dw24.sh")
            self.assertEqual(gen.session_name, "dw24")
            self.assertTrue(bool(gen.output_path.stat().st_mode & stat.S_IXUSR))

            text = gen.output_path.read_text(encoding="utf-8")
            self.assertIn("SESSION_NAME=dw24", text)
            self.assertIn("hf download markldn/Unlimited-SVG-GGUF", text)
            self.assertIn("aria2_download", text)

            # Verify generated script passes bash syntax check (`bash -n`)
            check = subprocess.run(
                ["bash", "-n", str(gen.output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stderr)

            # Verify list_dw_files returns sorted scripts
            names = [f.name for f in list_dw_files(dws)]
            self.assertEqual(names, ["dw2.sh", "dw23.sh", "dw24.sh"])

    def test_generate_dw_file_with_datasets_and_portable_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            # Simulate an external drive mounted at an arbitrary path with spaces
            mount = Path(tmp) / "my external mount"
            models_root = mount / "models"
            dws = models_root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)

            t1 = ts / "t1"
            t1.write_text(
                "text:\n"
                "unsloth/Qwen-GGUF/Qwen-Q8_0.gguf\n"
                "\n"
                "datasets:\n"
                "HuggingFaceFW/fineweb\n"
                "org/MyDS/splits\n"
                "org/MyDS/train.parquet\n"
                "\n"
                "datasets/vision:\n"
                "-My Folder\n"
                "https://github.com/org/ds-repo.git\n",
                encoding="utf-8",
            )

            gen = generate_dw_file(t1, dws_dir=dws, models_root=models_root)
            assert gen.output_path is not None
            text = gen.output_path.read_text(encoding="utf-8")

            # Portable sibling DATASETS_ROOT derived from MODELS_ROOT
            self.assertIn('MODELS_ROOT="${MODELS_ROOT:-$DEFAULT_MODELS_ROOT}"', text)
            self.assertIn('DATASETS_ROOT="${DATASETS_ROOT:-$(dirname "$MODELS_ROOT")/datasets}"', text)
            self.assertIn('mkdir -p "$DATASETS_ROOT"', text)

            # Dataset commands use --repo-type dataset and $DATASETS_ROOT
            self.assertIn(
                'hf download --repo-type dataset HuggingFaceFW/fineweb --local-dir "$DATASETS_ROOT"/fineweb',
                text,
            )
            self.assertIn(
                "hf download --repo-type dataset org/MyDS --include 'splits/*' --local-dir \"$DATASETS_ROOT\"/myds",
                text,
            )
            self.assertIn(
                'aria2_download https://huggingface.co/datasets/org/MyDS/resolve/main/train.parquet "$DATASETS_ROOT" train.parquet',
                text,
            )
            self.assertIn(
                "git clone https://github.com/org/ds-repo.git \"$DATASETS_ROOT\"/'vision/My Folder/ds-repo-git'",
                text,
            )

            # Verify valid bash syntax
            check = subprocess.run(
                ["bash", "-n", str(gen.output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stderr)

    def test_generate_dw_file_with_explicit_custom_datasets_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "drive"
            models_root = mount / "models"
            custom_datasets = Path(tmp) / "custom_datasets"
            dws = models_root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)

            t1 = ts / "t1"
            t1.write_text("datasets:\norg/ds\n", encoding="utf-8")

            gen = generate_dw_file(
                t1,
                dws_dir=dws,
                models_root=models_root,
                datasets_root=custom_datasets,
            )
            assert gen.output_path is not None
            text = gen.output_path.read_text(encoding="utf-8")

            self.assertIn(f"DEFAULT_DATASETS_ROOT={custom_datasets}", text)
            self.assertIn('DATASETS_ROOT="${DATASETS_ROOT:-$DEFAULT_DATASETS_ROOT}"', text)

            check = subprocess.run(
                ["bash", "-n", str(gen.output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stderr)


if __name__ == "__main__":
    unittest.main()
