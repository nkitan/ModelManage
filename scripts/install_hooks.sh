#!/usr/bin/env bash
# Install tracked git hooks (pre-commit automatic version bump).
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"

if [[ ! -d "$REPO_ROOT/.git" ]]; then
    printf 'Error: not a git checkout: %s\n' "$REPO_ROOT" >&2
    exit 1
fi

git -C "$REPO_ROOT" config core.hooksPath scripts/hooks
printf 'Installed git hooks from scripts/hooks (core.hooksPath=scripts/hooks)\n'
