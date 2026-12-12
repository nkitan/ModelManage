#!/usr/bin/env python3
"""Build a standalone single-file zipapp executable (`dist/mm`) using Python stdlib."""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
import tempfile
import zipapp
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = REPO_ROOT / "src" / "modelmanage"
DEFAULT_OUTPUT = REPO_ROOT / "dist" / "mm"
DEFAULT_INTERPRETER = "/usr/bin/env python3"

ENTRYPOINT_SOURCE = """from __future__ import annotations

import sys
from modelmanage.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
"""


def _ignore_pycache(_directory: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if name == "__pycache__" or name.endswith((".pyc", ".pyo"))
    }


def build_zipapp(
    output_path: Path = DEFAULT_OUTPUT,
    *,
    source_pkg: Path = DEFAULT_SOURCE,
    interpreter: str = DEFAULT_INTERPRETER,
    compressed: bool = True,
) -> Path:
    """Bundle `source_pkg` into an executable Python zipapp archive."""
    resolved_src = source_pkg.expanduser().resolve()
    if not resolved_src.is_dir() or not (resolved_src / "__init__.py").is_file():
        raise FileNotFoundError(f"Package directory not found: {resolved_src}")

    resolved_out = output_path.expanduser().resolve()
    resolved_out.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="modelmanage_zipapp_") as tmp:
        stage_dir = Path(tmp) / "stage"
        stage_dir.mkdir()
        shutil.copytree(
            resolved_src,
            stage_dir / resolved_src.name,
            ignore=_ignore_pycache,
        )
        (stage_dir / "__main__.py").write_text(ENTRYPOINT_SOURCE, encoding="utf-8")

        zipapp.create_archive(
            stage_dir,
            target=resolved_out,
            interpreter=interpreter,
            compressed=compressed,
        )

    mode = resolved_out.stat().st_mode
    os.chmod(resolved_out, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return resolved_out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a single-file executable zipapp for ModelManage (no pip required)."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output executable path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument(
        "--interpreter",
        type=str,
        default=DEFAULT_INTERPRETER,
        help=f"Shebang interpreter (default: {DEFAULT_INTERPRETER!r})",
    )
    parser.add_argument(
        "--no-compress",
        action="store_true",
        help="Disable zip compression inside the archive",
    )
    args = parser.parse_args(argv)

    try:
        built = build_zipapp(
            args.output,
            interpreter=args.interpreter,
            compressed=not args.no_compress,
        )
    except (FileNotFoundError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    size_kb = built.stat().st_size / 1024.0
    print(f"Built {built} ({size_kb:.1f} KiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
