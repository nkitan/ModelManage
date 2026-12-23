"""Tests for Podlab sync config and publishing."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from modelmanage.config import WorkspaceConfig
from modelmanage.sync import publish_models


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
                self.assertIn(model["storageType"], ("internal", "external"))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
