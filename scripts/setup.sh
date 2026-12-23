#!/usr/bin/env bash
# Build the standalone ModelManage zipapp (`dist/mm`) and install it into ~/.local/bin/mm.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
BUILD_SCRIPT="$SCRIPT_DIR/build_zipapp.py"
DIST_BIN="$REPO_ROOT/dist/mm"

BIN_DIR="${HOME}/.local/bin"
USE_SYMLINK=0
NO_COMPRESS=0

usage() {
    cat <<EOF
Usage: $(basename "$0") [OPTIONS]

Build the standalone 'mm' zipapp and install it into ~/.local/bin/mm.

Options:
  --bin-dir DIR   Install directory (default: \$HOME/.local/bin)
  --symlink       Symlink dist/mm into BIN_DIR instead of copying
  --no-compress   Disable zip compression when building the zipapp
  -h, --help      Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --bin-dir)
            if [[ $# -lt 2 || -z "$2" ]]; then
                echo "Error: --bin-dir requires a directory path" >&2
                exit 2
            fi
            BIN_DIR="$2"
            shift 2
            ;;
        --bin-dir=*)
            BIN_DIR="${1#*=}"
            if [[ -z "$BIN_DIR" ]]; then
                echo "Error: --bin-dir requires a directory path" >&2
                exit 2
            fi
            shift
            ;;
        --symlink)
            USE_SYMLINK=1
            shift
            ;;
        --no-compress)
            NO_COMPRESS=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Error: Unknown option '$1'" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required (3.10+)." >&2
    exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY_VER="$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
    echo "Error: Python 3.10+ is required (found $PY_VER)." >&2
    exit 1
fi

if [[ ! -f "$BUILD_SCRIPT" ]]; then
    echo "Error: Build script not found: $BUILD_SCRIPT" >&2
    exit 1
fi

BUILD_ARGS=(-o "$DIST_BIN")
if [[ "$NO_COMPRESS" -eq 1 ]]; then
    BUILD_ARGS+=(--no-compress)
fi

python3 "$BUILD_SCRIPT" "${BUILD_ARGS[@]}"

mkdir -p "$BIN_DIR"
INSTALL_PATH="$BIN_DIR/mm"

if [[ "$USE_SYMLINK" -eq 1 ]]; then
    ln -sfn "$DIST_BIN" "$INSTALL_PATH"
    echo "Linked $INSTALL_PATH -> $DIST_BIN"
else
    TMP_BIN="$(mktemp "$BIN_DIR/.mm.tmp.XXXXXX")"
    trap 'rm -f "$TMP_BIN"' EXIT
    cp "$DIST_BIN" "$TMP_BIN"
    chmod 0755 "$TMP_BIN"
    mv -f "$TMP_BIN" "$INSTALL_PATH"
    trap - EXIT
    echo "Installed $INSTALL_PATH"
fi

VERSION_OUT="$("$INSTALL_PATH" --version)"
echo "Verified: $VERSION_OUT"

case ":${PATH:-}:" in
    *":${BIN_DIR}:"*) ;;
    *)
        echo ""
        echo "Note: $BIN_DIR is not in your PATH. Add it to your shell profile:"
        echo "  export PATH=\"$BIN_DIR:\$PATH\""
        ;;
esac

if [[ -d "$REPO_ROOT/.git" && -x "$REPO_ROOT/scripts/install_hooks.sh" ]]; then
    "$REPO_ROOT/scripts/install_hooks.sh" >/dev/null || true
fi

if [[ -f "$REPO_ROOT/mm.conf" && -z "${MODELMANAGE_CONF:-}" ]]; then
    echo ""
    echo "Tip: Point mm at this repo's config from anywhere with:"
    echo "  export MODELMANAGE_CONF=\"$REPO_ROOT/mm.conf\""
fi
