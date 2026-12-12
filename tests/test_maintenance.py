"""Tests for model linking, cleanup, and GGUF deduplication."""

from __future__ import annotations

import os
import struct
import tempfile
import unittest
from pathlib import Path

from modelmanage.cleanup import (
    execute_cleanup,
    find_dangling_symlinks,
    find_empty_dirs,
    find_partial_downloads,
    find_weightless_repos,
)
from modelmanage.dedupe import (
    connect_cache,
    deduplicate_exact_groups,
    find_duplicates,
    scan_ggufs,
)
from modelmanage.linker import link_models


def _make_minimal_gguf(payload: bytes, metadata_val: str = "a") -> bytes:
    """Build a valid minimal GGUF v3 file with 1 string metadata KV and 0 tensors."""
    key = b"general.name"
    val = metadata_val.encode("utf-8")
    header = bytearray()
    header += b"GGUF"
    header += struct.pack("<I", 3)   # version 3
    header += struct.pack("<Q", 0)   # tensor_count
    header += struct.pack("<Q", 1)   # kv_count
    header += struct.pack("<Q", len(key)) + key
    header += struct.pack("<I", 8)   # GGUF_STRING
    header += struct.pack("<Q", len(val)) + val
    # Align to 32 bytes
    pad = (-len(header)) % 32
    header += b"\x00" * pad
    return bytes(header) + payload


class LinkerTests(unittest.TestCase):
    def test_link_models_create_prune_collision_and_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            all_dir = root / "all"
            (root / "text").mkdir()
            (root / "coder").mkdir()

            m1 = root / "text" / "alpha-Q8_0.gguf"
            m2 = root / "coder" / "alpha-Q8_0.gguf"  # collision
            m3 = root / "coder" / "beta-Q4_K.gguf"
            for p in (m1, m2, m3):
                p.write_bytes(b"GGUF")

            all_dir.mkdir()
            broken = all_dir / "broken.gguf"
            broken.symlink_to(root / "text" / "nonexistent.gguf")

            # Dry-run should not modify anything
            dry = link_models(root, all_dir, dry_run=True)
            self.assertEqual(len(dry.pruned), 1)
            self.assertEqual(len(dry.created), 2)
            self.assertEqual(len(dry.collisions), 1)
            self.assertTrue(broken.is_symlink())

            # Real run
            real = link_models(root, all_dir, dry_run=False)
            self.assertEqual(len(real.pruned), 1)
            self.assertEqual(len(real.created), 2)
            self.assertEqual(len(real.collisions), 1)
            self.assertFalse(broken.is_symlink())
            self.assertTrue((all_dir / "alpha-Q8_0.gguf").is_symlink())
            self.assertTrue((all_dir / "beta-Q4_K.gguf").is_symlink())

            # Second run should report already_linked
            again = link_models(root, all_dir, dry_run=False)
            self.assertEqual(len(again.created), 0)
            self.assertEqual(len(again.already_linked), 2)


class CleanupTests(unittest.TestCase):
    def test_cleanup_detectors_and_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "all").mkdir()
            (root / "text" / "empty_sub").mkdir(parents=True)
            (root / "video" / "code-only-repo").mkdir(parents=True)
            (root / "video" / "code-only-repo" / "README.md").write_text("hi", encoding="utf-8")
            (root / "video" / "real-model").mkdir(parents=True)
            (root / "video" / "real-model" / "weights.safetensors").write_bytes(b"1234")

            partial = root / "text" / "model.gguf.aria2"
            partial.write_bytes(b"partial")

            dangling = root / "all" / "ghost.gguf"
            dangling.symlink_to(root / "text" / "missing.gguf")

            d_items = find_dangling_symlinks(root)
            p_items = find_partial_downloads(root)
            e_items = find_empty_dirs(root)
            w_items = find_weightless_repos(root)

            self.assertEqual(len(d_items), 1)
            self.assertEqual(len(p_items), 1)
            self.assertEqual(len(e_items), 1)
            self.assertEqual(len(w_items), 1)
            self.assertEqual(w_items[0].path.name, "code-only-repo")

            # Dry-run leaves everything intact
            all_items = d_items + p_items + e_items + w_items
            dry = execute_cleanup(all_items, apply=False)
            self.assertEqual(len(dry.executed), 0)
            self.assertTrue(partial.exists())

            # Apply deletes all 4 targets, preserving real-model
            live = execute_cleanup(all_items, apply=True)
            self.assertEqual(len(live.executed), 4)
            self.assertEqual(len(live.errors), 0)
            self.assertFalse(dangling.is_symlink())
            self.assertFalse(partial.exists())
            self.assertFalse((root / "text" / "empty_sub").exists())
            self.assertFalse((root / "video" / "code-only-repo").exists())
            self.assertTrue((root / "video" / "real-model" / "weights.safetensors").exists())


class DedupeTests(unittest.TestCase):
    def test_exact_and_payload_duplicates_with_symlink_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").mkdir()
            (root / "b").mkdir()
            (root / "c").mkdir()

            payload = b"\xAB" * 4096
            g1 = _make_minimal_gguf(payload, metadata_val="model_v1")
            g2 = _make_minimal_gguf(payload, metadata_val="model_v1_renamed_longer_meta")

            f1 = root / "a" / "m1.gguf"
            f2 = root / "b" / "m1_copy.gguf"
            f3 = root / "c" / "m1_retagged.gguf"
            f1.write_bytes(g1)
            f2.write_bytes(g1)
            f3.write_bytes(g2)

            files = scan_ggufs(root)
            self.assertEqual(len(files), 3)

            db = connect_cache(root / "cache.sqlite3", sample_bytes=1024)
            try:
                exact = find_duplicates(
                    files, db, kind="exact", sample_bytes=1024, chunk_bytes=2048, quick_only=False, quiet=True
                )
                self.assertEqual(len(exact), 1)
                self.assertEqual({f.path for f in exact[0]}, {f1.resolve(), f2.resolve()})

                payload_dups = find_duplicates(
                    files, db, kind="payload", sample_bytes=1024, chunk_bytes=2048, quick_only=False, quiet=True
                )
                self.assertEqual(len(payload_dups), 1)
                self.assertEqual(len(payload_dups[0]), 3)

                ops = deduplicate_exact_groups(exact, action="symlink", apply=True)
                self.assertEqual(len(ops), 1)
                self.assertTrue(f2.is_symlink())
                self.assertEqual(f2.resolve(), f1.resolve())
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
