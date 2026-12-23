#!/usr/bin/env python3
"""Deterministically read, check, or bump ModelManage's semantic version."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
INIT_REL = Path("src/modelmanage/__init__.py")
PYPROJECT_REL = Path("pyproject.toml")

_INIT_RE = re.compile(r'^(__version__\s*=\s*")(\d+\.\d+\.\d+)(")', re.MULTILINE)
_PYPROJECT_RE = re.compile(r'^(version\s*=\s*")(\d+\.\d+\.\d+)(")', re.MULTILINE)
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def parse_version(raw: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.match(raw.strip())
    if not match:
        raise ValueError(f"Invalid semantic version '{raw}' (expected MAJOR.MINOR.PATCH)")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump_semver(current: str, part: str = "patch") -> str:
    major, minor, patch = parse_version(current)
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError(f"Unsupported bump part: {part}")


def read_versions(repo_root: Path = REPO_ROOT) -> tuple[str, str]:
    init_text = (repo_root / INIT_REL).read_text(encoding="utf-8")
    pyproject_text = (repo_root / PYPROJECT_REL).read_text(encoding="utf-8")
    m_init = _INIT_RE.search(init_text)
    m_py = _PYPROJECT_RE.search(pyproject_text)
    if not m_init:
        raise ValueError(f"Could not find __version__ in {repo_root / INIT_REL}")
    if not m_py:
        raise ValueError(f"Could not find version in {repo_root / PYPROJECT_REL}")
    return m_init.group(2), m_py.group(2)


def write_version(repo_root: Path, new_version: str) -> None:
    parse_version(new_version)
    init_path = repo_root / INIT_REL
    pyproject_path = repo_root / PYPROJECT_REL
    init_text = init_path.read_text(encoding="utf-8")
    pyproject_text = pyproject_path.read_text(encoding="utf-8")
    new_init, n1 = _INIT_RE.subn(rf"\g<1>{new_version}\g<3>", init_text, count=1)
    new_py, n2 = _PYPROJECT_RE.subn(rf"\g<1>{new_version}\g<3>", pyproject_text, count=1)
    if n1 != 1 or n2 != 1:
        raise ValueError("Failed to update version in __init__.py or pyproject.toml")
    init_path.write_text(new_init, encoding="utf-8")
    pyproject_path.write_text(new_py, encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bump ModelManage semantic version.")
    parser.add_argument("--part", choices=["patch", "minor", "major"], default="patch",
                        help="Version component to bump (default: patch)")
    parser.add_argument("--set", dest="explicit", default=None, help="Set an explicit X.Y.Z version")
    parser.add_argument("--check", action="store_true", help="Verify __init__.py and pyproject.toml match")
    parser.add_argument("--dry-run", action="store_true", help="Print target version without writing files")
    parser.add_argument("--repo", type=Path, default=REPO_ROOT, help="Repository root path")
    args = parser.parse_args(argv)

    repo_root = args.repo.expanduser().resolve()
    try:
        init_ver, py_ver = read_versions(repo_root)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if init_ver != py_ver:
        print(f"Error: version mismatch ({INIT_REL}={init_ver}, {PYPROJECT_REL}={py_ver})", file=sys.stderr)
        return 1
    if args.check:
        print(init_ver)
        return 0
    try:
        target = args.explicit if args.explicit is not None else bump_semver(init_ver, args.part)
        parse_version(target)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"{init_ver} -> {target}")
        return 0
    write_version(repo_root, target)
    print(f"{init_ver} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
