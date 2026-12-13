"""Tests for `dw<X>.sh` script generation and numbering."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from modelmanage.generator import (
    generate_dw_file,
    list_dw_files,
    next_dw_number,
    render_manifest_tree,
)
from modelmanage.manifest import parse_manifest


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

    def _create_mock_bin(
        self,
        bin_dir: Path,
        log_file: Path,
        *,
        findmnt_target: str = "/mnt/modelsext",
        is_mountpoint: bool = True,
        umount_rc: int = 0,
    ) -> None:
        bin_dir.mkdir(parents=True, exist_ok=True)
        scripts = {
            "sleep": "#!/usr/bin/env bash\nexit 0\n",
            "sync": f"#!/usr/bin/env bash\necho \"sync\" >> {log_file!s}\nexit 0\n",
            "findmnt": (
                "#!/usr/bin/env bash\n"
                f"printf '%s\\n' {findmnt_target!r}\n"
            ),
            "mountpoint": (
                "#!/usr/bin/env bash\n"
                f"exit {0 if is_mountpoint else 1}\n"
            ),
            "sudo": (
                "#!/usr/bin/env bash\n"
                f"echo \"sudo pwd=$PWD args=$*\" >> {log_file!s}\n"
                'if [ "${1:-}" = "umount" ]; then\n'
                f"    exit {umount_rc}\n"
                "fi\n"
                "exit 0\n"
            ),
        }
        for name, body in scripts.items():
            path = bin_dir / name
            path.write_text(body, encoding="utf-8")
            os.chmod(path, 0o755)

    def test_default_template_uses_root_umount_not_dev_sda1(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "my drive"
            models_root = mount / "models"
            dws = models_root / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            t1 = ts / "t1"
            t1.write_text("# empty manifest\n", encoding="utf-8")

            gen = generate_dw_file(t1, dws_dir=dws, models_root=models_root)
            assert gen.output_path is not None
            text = gen.output_path.read_text(encoding="utf-8")

            self.assertNotIn("/dev/sda1", text)
            self.assertIn("DEFAULT_AUTO_UMOUNT=0", text)
            self.assertIn("DEFAULT_AUTO_SHUTDOWN=0", text)
            self.assertIn("sudo umount", text)
            self.assertIn("sudo shutdown -h now", text)

            # Default execution (inside tmux) must NOT unmount or shut down
            bin_dir = Path(tmp) / "bin"
            log_file = Path(tmp) / "calls.log"
            self._create_mock_bin(bin_dir, log_file, findmnt_target=str(mount))
            env = dict(os.environ)
            env["TMUX"] = "/tmp/tmux-test,1,0"
            env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"

            proc = subprocess.run(
                ["bash", str(gen.output_path)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertFalse(log_file.exists())

    def test_graceful_umount_and_shutdown_runtime_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            mount = Path(tmp) / "ext drive"
            models_root = mount / "models"
            dws = Path(tmp) / "dws"
            ts = dws / "ts"
            ts.mkdir(parents=True)
            t1 = ts / "t1"
            t1.write_text("# empty manifest\n", encoding="utf-8")

            gen = generate_dw_file(
                t1,
                dws_dir=dws,
                models_root=models_root,
                umount=True,
                shutdown=True,
            )
            assert gen.output_path is not None
            text = gen.output_path.read_text(encoding="utf-8")
            self.assertIn("DEFAULT_AUTO_UMOUNT=1", text)
            self.assertIn("DEFAULT_AUTO_SHUTDOWN=1", text)

            check = subprocess.run(
                ["bash", "-n", str(gen.output_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stderr)

            # 1. Happy path: leaves mountpoint (cd /), syncs, unmounts, then shuts down
            bin_dir = Path(tmp) / "bin_ok"
            log_file = Path(tmp) / "ok.log"
            self._create_mock_bin(bin_dir, log_file, findmnt_target=str(mount))
            env = dict(os.environ)
            env["TMUX"] = "/tmp/tmux-test,1,0"
            env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"

            proc = subprocess.run(
                ["bash", str(gen.output_path)],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            calls = log_file.read_text(encoding="utf-8").splitlines()
            self.assertIn(f"sudo pwd=/ args=umount {mount}", calls)
            self.assertIn("sudo pwd=/ args=shutdown -h now", calls)
            self.assertLess(
                calls.index(f"sudo pwd=/ args=umount {mount}"),
                calls.index("sudo pwd=/ args=shutdown -h now"),
            )

            # 2. Failure path: if umount fails (busy), retry 3 times and skip shutdown
            bin_busy = Path(tmp) / "bin_busy"
            log_busy = Path(tmp) / "busy.log"
            self._create_mock_bin(
                bin_busy, log_busy, findmnt_target=str(mount), umount_rc=32
            )
            env_busy = dict(env)
            env_busy["PATH"] = f"{bin_busy}:{os.environ.get('PATH', '')}"

            proc_busy = subprocess.run(
                ["bash", str(gen.output_path)],
                env=env_busy,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_busy.returncode, 1)
            self.assertIn("Skipping shutdown because unmount failed", proc_busy.stderr)
            busy_calls = log_busy.read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                busy_calls.count(f"sudo pwd=/ args=umount {mount}"), 3
            )
            self.assertNotIn("sudo pwd=/ args=shutdown -h now", busy_calls)

            # 3. Safety guard: refuse to unmount "/"
            bin_root = Path(tmp) / "bin_root"
            log_root = Path(tmp) / "root.log"
            self._create_mock_bin(bin_root, log_root, findmnt_target="/")
            env_root = dict(env)
            env_root["PATH"] = f"{bin_root}:{os.environ.get('PATH', '')}"

            proc_root = subprocess.run(
                ["bash", str(gen.output_path), "--no-shutdown"],
                env=env_root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_root.returncode, 1)
            self.assertIn("Refusing to unmount '/'", proc_root.stderr)
            self.assertFalse(log_root.exists())

            # 4. Runtime override: --no-umount --no-shutdown skips both; --umount-target overrides
            log_override = Path(tmp) / "override.log"
            self._create_mock_bin(bin_dir, log_override, findmnt_target=str(mount))
            proc_skip = subprocess.run(
                ["bash", str(gen.output_path), "--no-umount", "--no-shutdown"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_skip.returncode, 0, msg=proc_skip.stderr)
            self.assertFalse(log_override.exists())

            custom_target = "/mnt/custom target"
            proc_target = subprocess.run(
                [
                    "bash",
                    str(gen.output_path),
                    "--no-shutdown",
                    "--umount-target",
                    custom_target,
                ],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_target.returncode, 0, msg=proc_target.stderr)
            target_calls = log_override.read_text(encoding="utf-8").splitlines()
            self.assertIn(f"sudo pwd=/ args=umount {custom_target}", target_calls)

            # 5. Invalid CLI argument returns exit 2
            proc_bad = subprocess.run(
                ["bash", str(gen.output_path), "--unknown-flag"],
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_bad.returncode, 2)

    def test_render_manifest_tree_structure_and_overrides(self):
        manifest_text = (
            "image/ideogram-4.6-dev:\n"
            "https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/resolve/main/vae/flux2-vae.safetensors\n"
            "-loras\n"
            "https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/resolve/main/loras/magic_lora.safetensors\n"
            "-\n"
            "https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy/resolve/main/text_encoders/encoder.safetensors\n"
            "\n"
            "video:\n"
            "https://github.com/org/VideoRepo.git\n"
            "org/Wan-GGUF/subdir\n"
            "\n"
            "datasets:\n"
            "harness-hub/UltraTerminal\n"
        )
        parsed = parse_manifest(manifest_text)
        tree = render_manifest_tree(
            parsed,
            models_root=Path("/mnt/ext/models"),
            datasets_root=Path("/mnt/ext/datasets"),
            category_dirs={"video": Path("/mnt/fast/video")},
        )

        self.assertIn("/mnt/ext/models/", tree)
        self.assertIn("ideogram-4.6-dev/", tree)
        self.assertIn("loras/", tree)
        self.assertIn("magic_lora.safetensors", tree)
        self.assertIn("flux2-vae.safetensors", tree)
        self.assertIn("encoder.safetensors", tree)

        # External category override appears under its own root
        self.assertIn("/mnt/fast/video/", tree)
        self.assertIn("VideoRepo-git/  [git: https://github.com/org/VideoRepo.git]", tree)
        self.assertIn("wan-gguf/", tree)
        self.assertIn("subdir/  [hf dir: org/Wan-GGUF/subdir]", tree)

        # Datasets appear under datasets_root
        self.assertIn("/mnt/ext/datasets/", tree)
        self.assertIn("ultraterminal/  [hf dataset: harness-hub/UltraTerminal]", tree)

        # Empty manifest renders cleanly
        empty_tree = render_manifest_tree(parse_manifest("# only comments\n"))
        self.assertEqual(empty_tree, "(no download entries)")


if __name__ == "__main__":
    unittest.main()
