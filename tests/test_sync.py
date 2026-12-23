"""Tests for Podlab sync config and publishing."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from modelmanage.config import WorkspaceConfig
from modelmanage.sync import _storage_type, publish_models


class _Handler(BaseHTTPRequestHandler):
    received: list[dict] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        type(self).received.append(json.loads(self.rfile.read(length)))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"success"}')

    def log_message(self, *args):
        pass


class SyncTests(unittest.TestCase):
    def test_config_parses_model_manage_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "models"
            root.mkdir()
            conf = Path(tmp) / "mm.conf"
            conf.write_text(
                f"root = {root}\n\n[model_manage]\nsync_endpoint = http://localhost:9/sync\n"
                "system_tag = testbox\nmodel_store_paths = [\"/mnt/models\"]\n",
                encoding="utf-8",
            )
            cfg = WorkspaceConfig.resolve(config_file=conf)
            self.assertEqual(cfg.sync_endpoint, "http://localhost:9/sync")
            self.assertEqual(cfg.system_tag, "testbox")

    def test_publish_models_posts_metadata(self):
        _Handler.received = []
        server = HTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "models"
                cat = root / "text"
                cat.mkdir(parents=True)
                (cat / "Llama-7B-Q4_K_M.gguf").write_bytes(b"x" * 16)
                conf = Path(tmp) / "mm.conf"
                conf.write_text(
                    f"root = {root}\n\n[model_manage]\nsync_endpoint = http://127.0.0.1:{server.server_port}/sync\n"
                    "system_tag = testbox\n",
                    encoding="utf-8",
                )
                cfg = WorkspaceConfig.resolve(config_file=conf)
                self.assertEqual(publish_models(cfg, quiet=True), 0)
                self.assertEqual(len(_Handler.received), 1)
                body = _Handler.received[0]
                self.assertEqual(body["systemTag"], "testbox")
                self.assertEqual(len(body["models"]), 1)
                model = body["models"][0]
                self.assertEqual(model["name"], "Llama-7B-Q4_K_M")
                self.assertEqual(model["quantization"], "Q4_K_M")
                self.assertEqual(model["format"], "GGUF")
                self.assertEqual(model["sizeBytes"], 16)
                self.assertEqual(model["modelType"], "text")
                self.assertEqual(model["folder"], "text")
                self.assertEqual(model["storageType"], "internal")
        finally:
            server.shutdown()
            server.server_close()

    def test_publish_models_includes_external_disks_tagged_external(self):
        _Handler.received = []
        server = HTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                root = base / "models"
                internal = root / "text" / "Internal-7B-Q4_K_M.gguf"
                internal.parent.mkdir(parents=True)
                internal.write_bytes(b"I" * 16)

                # Nested category layout on an attached external disk.
                external_parent = base / "external_drive" / "models"
                external_nested = external_parent / "vision" / "External-13B-Q8_0.gguf"
                external_nested.parent.mkdir(parents=True)
                external_nested.write_bytes(b"E" * 32)

                # Flat external store containing a symlinked weight.
                external_flat = base / "flat_external"
                external_flat.mkdir()
                canonical = base / "canonical" / "Linked-3B-Q5_K_M.gguf"
                canonical.parent.mkdir(parents=True)
                canonical.write_bytes(b"L" * 24)
                (external_flat / canonical.name).symlink_to(canonical)

                conf = base / "mm.conf"
                conf.write_text(
                    f"root = {root}\n\n[model_manage]\n"
                    f"sync_endpoint = http://127.0.0.1:{server.server_port}/sync\n"
                    "system_tag = testbox\n"
                    f"model_store_paths = {json.dumps([str(external_parent), str(external_flat)])}\n",
                    encoding="utf-8",
                )
                cfg = WorkspaceConfig.resolve(config_paths=[conf])
                self.assertEqual(publish_models(cfg, quiet=True), 0)
                self.assertEqual(len(_Handler.received), 1)
                models = {m["name"]: m for m in _Handler.received[0]["models"]}
                self.assertEqual(
                    set(models),
                    {
                        "Internal-7B-Q4_K_M",
                        "External-13B-Q8_0",
                        "Linked-3B-Q5_K_M",
                    },
                )
                self.assertEqual(models["Internal-7B-Q4_K_M"]["storageType"], "internal")
                self.assertEqual(models["External-13B-Q8_0"]["storageType"], "external")
                self.assertEqual(models["External-13B-Q8_0"]["systemTag"], "external")
                self.assertEqual(models["External-13B-Q8_0"]["tags"], ["external"])
                self.assertEqual(models["Internal-7B-Q4_K_M"]["systemTag"], "testbox")
                self.assertEqual(models["External-13B-Q8_0"]["modelType"], "vision")
                self.assertEqual(models["External-13B-Q8_0"]["sizeBytes"], 32)
                self.assertEqual(models["Linked-3B-Q5_K_M"]["storageType"], "external")
                self.assertEqual(models["Linked-3B-Q5_K_M"]["systemTag"], "external")
                self.assertEqual(models["Linked-3B-Q5_K_M"]["tags"], ["external"])
                self.assertEqual(models["Linked-3B-Q5_K_M"]["modelType"], "flat_external")
        finally:
            server.shutdown()
            server.server_close()

    def test_storage_type_mounts_and_store_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "models"
            nested = root / "text" / "Nested.gguf"
            external = base / "mnt" / "drive"
            external_file = external / "audio" / "External.gguf"
            nested.parent.mkdir(parents=True)
            external_file.parent.mkdir(parents=True)
            nested.write_bytes(b"n")
            external_file.write_bytes(b"e")

            cfg = WorkspaceConfig.resolve(root=root, config_paths=[])
            self.assertEqual(_storage_type(cfg, str(nested)), "internal")
            self.assertEqual(_storage_type(cfg, str(external_file)), "external")

            conf = base / "mm.conf"
            conf.write_text(
                f"root = {root}\n"
                f"model_store_paths = {json.dumps([str(root), str(external)])}\n",
                encoding="utf-8",
            )
            cfg_with_store = WorkspaceConfig.resolve(config_paths=[conf])
            # A store explicitly configured as external wins even when it is
            # the workspace root (e.g. a mounted external-drive layout).
            self.assertEqual(_storage_type(cfg_with_store, str(nested)), "external")
            self.assertEqual(_storage_type(cfg_with_store, str(external_file)), "external")


if __name__ == "__main__":
    unittest.main()
