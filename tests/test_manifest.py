"""Tests for manifest (`t` file) creation, numbering, and parsing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modelmanage.manifest import (
    create_t_file,
    list_t_files,
    next_t_number,
    normalize_filename,
    parse_manifest,
    resolve_t_file,
)


class ManifestTests(unittest.TestCase):
    def test_next_t_number_empty_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts_dir = Path(tmp) / "dws" / "ts"
            self.assertEqual(next_t_number(ts_dir), 1)

    def test_next_t_number_increments_from_max(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts_dir = Path(tmp)
            (ts_dir / "example.t").write_text("# example\n", encoding="utf-8")
            for n in (1, 2, 10, 20):
                (ts_dir / f"t{n}").write_text("", encoding="utf-8")
            self.assertEqual(next_t_number(ts_dir), 21)
            listed = [f.number for f in list_t_files(ts_dir)]
            self.assertEqual(listed, [1, 2, 10, 20])

    def test_create_blank_t_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts_dir = Path(tmp) / "dws" / "ts"
            ts_dir.mkdir(parents=True)
            (ts_dir / "t20").write_text("text:\n", encoding="utf-8")

            created = create_t_file(ts_dir)
            self.assertEqual(created.name, "t21")
            self.assertEqual(created.read_text(encoding="utf-8"), "")

            # Refuses to overwrite without force
            with self.assertRaises(FileExistsError):
                create_t_file(ts_dir, number=21)

            # Overwrites with force and categories
            overwritten = create_t_file(
                ts_dir, number=21, categories=["text", "image"], force=True
            )
            self.assertEqual(overwritten, created)
            content = overwritten.read_text(encoding="utf-8")
            self.assertIn("text:\n", content)
            self.assertIn("image:\n", content)

    def test_resolve_t_file_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            ts_dir = Path(tmp)
            t19 = ts_dir / "t19"
            t20 = ts_dir / "t20"
            t19.write_text("", encoding="utf-8")
            t20.write_text("", encoding="utf-8")

            self.assertEqual(resolve_t_file(ts_dir, None), t20.resolve())
            self.assertEqual(resolve_t_file(ts_dir, "t19"), t19.resolve())
            self.assertEqual(resolve_t_file(ts_dir, "19"), t19.resolve())
            self.assertEqual(resolve_t_file(ts_dir, str(t19)), t19.resolve())

    def test_normalize_filename(self):
        self.assertEqual(
            normalize_filename("mmproj-BF16.gguf", repo_name="Qwen3-VL-GGUF"),
            "qwen3-vl-mmproj-BF16.gguf",
        )
        self.assertEqual(
            normalize_filename("Nanbeige4.3-3B-Q8_0.gguf"),
            "nanbeige4.3-3b-Q8_0.gguf",
        )
        self.assertEqual(normalize_filename("Config.JSON"), "config.json")

    def test_parse_manifest_all_entry_types(self):
        sample = """
        # comment
        image:
        markldn/Unlimited-SVG-GGUF
        https://huggingface.co/unsloth/MiniMax-H3-Image-GGUF/resolve/main/minimax_h3-UD-Q4_K_XL.gguf

        video:
        -MyModel
        https://github.com/NVlabs/Sana.git
        unsloth/Foo-GGUF/Foo-Q8_0.gguf
        AtomicChat/Ling-3.0-GGUF/AD-IQ3_M
        invalid_single_token
        """
        parsed = parse_manifest(sample)
        self.assertEqual(parsed.categories, ["image", "video"])
        self.assertEqual(len(parsed.entries), 5)
        self.assertEqual(len(parsed.warnings), 1)

        kinds = [e.kind for e in parsed.entries]
        self.assertEqual(kinds, ["hf_repo", "direct_url", "git", "hf_file", "hf_dir"])
        self.assertEqual(parsed.entries[2].target_dir, "./video/MyModel/Sana-git")
        self.assertEqual(parsed.entries[3].filename, "foo-Q8_0.gguf")
        self.assertEqual(parsed.entries[4].subpath, "AD-IQ3_M")

    def test_parse_manifest_datasets_entries(self):
        sample = """
        # Shorthand and URL before any category header should still route to datasets
        datasets/HuggingFaceFW/fineweb
        https://huggingface.co/datasets/org/MyDataset/resolve/main/train-00001.parquet
        https://huggingface.co/datasets/org/WholeDS

        datasets:
        org/SomeRepo
        org/SomeRepo/sub_dir
        org/SomeRepo/data.jsonl
        -CustomSub
        https://github.com/org/ds-tools.git

        datasets/vision:
        -OCR
        org/OcrDataset
        """
        parsed = parse_manifest(sample)
        self.assertEqual(len(parsed.warnings), 0)
        self.assertEqual(len(parsed.entries), 8)
        self.assertTrue(all(e.storage == "datasets" for e in parsed.entries))

        # 0: shorthand datasets/owner/repo without category header
        e0 = parsed.entries[0]
        self.assertEqual(e0.kind, "hf_repo")
        self.assertEqual(e0.repo_type, "dataset")
        self.assertEqual(e0.repo_id, "HuggingFaceFW/fineweb")
        self.assertEqual(e0.target_dir, "fineweb")

        # 1: direct HF dataset file URL
        e1 = parsed.entries[1]
        self.assertEqual(e1.kind, "direct_url")
        self.assertEqual(e1.repo_type, "dataset")
        self.assertEqual(e1.target_dir, ".")
        self.assertEqual(e1.filename, "train-00001.parquet")

        # 2: plain HF dataset repo URL
        e2 = parsed.entries[2]
        self.assertEqual(e2.kind, "hf_repo")
        self.assertEqual(e2.repo_type, "dataset")
        self.assertEqual(e2.repo_id, "org/WholeDS")
        self.assertEqual(e2.target_dir, "wholeds")

        # 3: whole HF repo under datasets:
        e3 = parsed.entries[3]
        self.assertEqual(e3.kind, "hf_repo")
        self.assertEqual(e3.repo_type, "dataset")
        self.assertEqual(e3.target_dir, "somerepo")

        # 4: HF dir under datasets:
        e4 = parsed.entries[4]
        self.assertEqual(e4.kind, "hf_dir")
        self.assertEqual(e4.repo_type, "dataset")
        self.assertEqual(e4.subpath, "sub_dir")
        self.assertEqual(e4.target_dir, "somerepo")

        # 5: HF file under datasets:
        e5 = parsed.entries[5]
        self.assertEqual(e5.kind, "hf_file")
        self.assertEqual(e5.repo_type, "dataset")
        self.assertEqual(e5.url, "https://huggingface.co/datasets/org/SomeRepo/resolve/main/data.jsonl")
        self.assertEqual(e5.target_dir, ".")

        # 6: git repo under datasets: + -CustomSub
        e6 = parsed.entries[6]
        self.assertEqual(e6.kind, "git")
        self.assertEqual(e6.base_dir, "CustomSub")
        self.assertEqual(e6.target_dir, "CustomSub/ds-tools-git")

        # 7: nested datasets/vision: + -OCR
        e7 = parsed.entries[7]
        self.assertEqual(e7.kind, "hf_repo")
        self.assertEqual(e7.base_dir, "vision/OCR")
        self.assertEqual(e7.target_dir, "vision/OCR/ocrdataset")


if __name__ == "__main__":
    unittest.main()
