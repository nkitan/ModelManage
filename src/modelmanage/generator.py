"""Download script (`dw<X>.sh`) discovery and generation."""

from __future__ import annotations

import os
import re
import shlex
import stat
from dataclasses import dataclass, field
from pathlib import Path

from .manifest import DownloadEntry, ParsedManifest, parse_manifest_file
from .fs import path_exists, path_is_dir, path_is_file, path_resolve

DW_FILE_RE = re.compile(r"^dw(\d+)\.sh$")


@dataclass(frozen=True)
class DwFileInfo:
    """Metadata about a `dw*.sh` download script."""

    name: str
    number: int | None
    path: Path
    size: int
    mtime: float


@dataclass(frozen=True)
class GeneratedScript:
    """Result of generating a `dw<X>.sh` file."""

    output_path: Path | None
    script_number: int | None
    session_name: str
    manifest: ParsedManifest
    content: str


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def list_dw_files(dws_dir: Path) -> list[DwFileInfo]:
    """List `dw*.sh` files in `dws_dir`, sorted with numbered scripts in numeric order."""
    if not path_is_dir(dws_dir):
        return []
    results: list[DwFileInfo] = []
    try:
        entries = sorted(os.scandir(dws_dir), key=lambda e: e.name)
    except OSError:
        return []
    for entry in entries:
        if not entry.name.endswith(".sh") or not entry.name.startswith("dw"):
            continue
        try:
            if not entry.is_file(follow_symlinks=True):
                continue
            st = entry.stat(follow_symlinks=True)
        except OSError:
            continue
        match = DW_FILE_RE.match(entry.name)
        num = int(match.group(1)) if match else None
        results.append(
            DwFileInfo(
                name=entry.name,
                number=num,
                path=dws_dir / entry.name,
                size=st.st_size,
                mtime=st.st_mtime,
            )
        )
    results.sort(key=lambda item: (item.number is None, item.number or 0, item.name))
    return results


def next_dw_number(*search_dirs: Path) -> int:
    """Determine the next `dw<X>.sh` number by scanning one or more directories."""
    max_num = 0
    seen: set[str] = set()
    for directory in search_dirs:
        if not directory or not path_is_dir(directory):
            continue
        resolved = str(path_resolve(directory))
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            entries = os.scandir(resolved)
        except OSError:
            continue
        with entries:
            for entry in entries:
                match = DW_FILE_RE.match(entry.name)
                if not match:
                    continue
                try:
                    if not entry.is_file(follow_symlinks=True):
                        continue
                except OSError:
                    continue
                max_num = max(max_num, int(match.group(1)))
    return max_num + 1


def resolve_dw_file(dws_dir: Path, ref: str | None = None, root_dir: Path | None = None) -> Path:
    """Resolve a `dw` script reference (None -> latest numbered, 'dw23.sh', '23', or path)."""
    if ref is None:
        numbered = [f for f in list_dw_files(dws_dir) if f.number is not None]
        if not numbered:
            raise FileNotFoundError(f"No numbered dw<N>.sh files found in {dws_dir}")
        return numbered[-1].path

    candidate = Path(ref).expanduser()
    if path_is_file(candidate):
        return path_resolve(candidate)

    for base in [dws_dir, root_dir]:
        if base is None:
            continue
        for name in (ref, f"{ref}.sh", f"dw{ref}.sh"):
            path = base / name
            if path_is_file(path):
                return path_resolve(path)

    raise FileNotFoundError(f"Download script not found: {ref} (checked {dws_dir})")


def _render_dataset_path(rel_path: str | None) -> str:
    cleaned = (rel_path or "").strip("/")
    if not cleaned or cleaned == ".":
        return '"$DATASETS_ROOT"'
    return f'"$DATASETS_ROOT"/{shell_quote(cleaned)}'


def _resolve_category_override(
    entry: DownloadEntry,
    category_dirs: dict[str, Path] | None,
) -> tuple[Path, Path] | None:
    """Return `(base_path, target_path)` if `entry.category` is overridden in `category_dirs`."""
    if not category_dirs or entry.storage != "models":
        return None

    cat = entry.category.strip().strip("/")
    mapped_root: Path | None = None
    extra_parts: list[str] = []

    if cat in category_dirs:
        mapped_root = category_dirs[cat]
    elif "/" in cat:
        top, rest = cat.split("/", 1)
        if top in category_dirs:
            mapped_root = category_dirs[top]
            extra_parts.extend(p for p in rest.split("/") if p)

    if mapped_root is None:
        return None

    if entry.subfolder:
        extra_parts.append(entry.subfolder)

    base_path = mapped_root.joinpath(*extra_parts) if extra_parts else mapped_root
    if entry.kind in ("direct_url", "hf_file"):
        target_path = base_path
    else:
        leaf = (entry.target_dir or "").rstrip("/").rsplit("/", 1)[-1]
        target_path = base_path / leaf if leaf else base_path
    return base_path, target_path


def _render_entry_commands(
    entry: DownloadEntry,
    *,
    category_dirs: dict[str, Path] | None = None,
) -> list[str]:
    lines: list[str] = []
    is_dataset = entry.storage == "datasets"
    repo_type_prefix = "--repo-type dataset " if entry.repo_type == "dataset" else ""

    if is_dataset:
        base_expr = _render_dataset_path(entry.base_dir)
        target_expr = _render_dataset_path(entry.target_dir)
    elif (override := _resolve_category_override(entry, category_dirs)) is not None:
        base_path, target_path = override
        base_expr = shell_quote(str(base_path))
        target_expr = shell_quote(str(target_path))
    else:
        base_expr = shell_quote(f"./{entry.base_dir}")
        target_expr = shell_quote(entry.target_dir or "")

    if entry.kind == "git":
        lines.append(f"mkdir -p {base_expr}")
        lines.append(f"git clone {shell_quote(entry.url or '')} {target_expr}")
    elif entry.kind in ("direct_url", "hf_file"):
        lines.append(
            "aria2_download "
            f"{shell_quote(entry.url or '')} "
            f"{target_expr} "
            f"{shell_quote(entry.filename or '')}"
        )
    elif entry.kind == "hf_repo":
        lines.append(f"mkdir -p {target_expr}")
        lines.append(
            f"hf download {repo_type_prefix}{shell_quote(entry.repo_id or '')} "
            f"--local-dir {target_expr}"
        )
    elif entry.kind == "hf_dir":
        lines.append(f"mkdir -p {target_expr}")
        lines.append(
            f"hf download {repo_type_prefix}{shell_quote(entry.repo_id or '')} "
            f"--include {shell_quote((entry.subpath or '') + '/*')} "
            f"--local-dir {target_expr}"
        )
    return lines


@dataclass
class _TreeNode:
    dirs: dict[str, "_TreeNode"] = field(default_factory=dict)
    dir_annotations: dict[str, list[str]] = field(default_factory=dict)
    files: list[tuple[str, str]] = field(default_factory=list)


def _entry_tree_annotation(entry: DownloadEntry) -> str:
    if entry.kind == "hf_repo":
        label = "hf dataset" if entry.repo_type == "dataset" else "hf repo"
        return f"[{label}: {entry.repo_id}]"
    if entry.kind == "hf_dir":
        label = "hf dataset dir" if entry.repo_type == "dataset" else "hf dir"
        return f"[{label}: {entry.repo_id}/{entry.subpath}]"
    if entry.kind == "git":
        return f"[git: {entry.url}]"
    return ""


def _resolve_entry_tree_location(
    entry: DownloadEntry,
    *,
    models_root: Path,
    datasets_root: Path,
    category_dirs: dict[str, Path] | None = None,
) -> tuple[Path, list[str], str | None, str]:
    """Return `(tree_root, dir_parts, leaf_file_or_none, annotation)` for dry-run preview."""
    if entry.storage == "datasets":
        tree_root = datasets_root
        raw_rel = entry.base_dir if entry.kind in ("direct_url", "hf_file") else (entry.target_dir or "")
        dir_parts = [p for p in raw_rel.strip("/").split("/") if p and p != "."]
    elif (override := _resolve_category_override(entry, category_dirs)) is not None:
        _, target_path = override
        try:
            rel = target_path.relative_to(models_root)
            tree_root = models_root
            dir_parts = [p for p in rel.parts if p and p != "."]
        except ValueError:
            cat = entry.category.strip().strip("/")
            assert category_dirs is not None
            if cat in category_dirs:
                mapped_root = category_dirs[cat]
            else:
                mapped_root = category_dirs[cat.split("/", 1)[0]]
            tree_root = mapped_root
            try:
                dir_parts = [p for p in target_path.relative_to(mapped_root).parts if p and p != "."]
            except ValueError:
                dir_parts = [target_path.name] if target_path.name else []
    else:
        tree_root = models_root
        raw_rel = entry.base_dir if entry.kind in ("direct_url", "hf_file") else (entry.target_dir or "")
        dir_parts = [p for p in raw_rel.strip("/").split("/") if p and p != "."]

    if entry.kind in ("direct_url", "hf_file"):
        return tree_root, dir_parts, entry.filename or "", ""

    if entry.kind == "hf_dir" and entry.subpath:
        dir_parts.extend(p for p in entry.subpath.strip("/").split("/") if p and p != ".")
    return tree_root, dir_parts, None, _entry_tree_annotation(entry)


def _render_tree_children(node: _TreeNode, prefix: str = "") -> list[str]:
    lines: list[str] = []
    children: list[tuple[str, str, _TreeNode | None, str]] = []

    for dir_name in sorted(node.dirs):
        anns = node.dir_annotations.get(dir_name, [])
        ann_str = " ".join(anns)
        children.append(("dir", dir_name, node.dirs[dir_name], ann_str))

    for file_name, ann_str in sorted(node.files):
        children.append(("file", file_name, None, ann_str))

    total = len(children)
    for idx, (kind, name, child_node, ann_str) in enumerate(children):
        is_last = idx == total - 1
        connector = "└── " if is_last else "├── "
        suffix = f"  {ann_str}" if ann_str else ""
        if kind == "dir":
            lines.append(f"{prefix}{connector}{name}/{suffix}")
            assert child_node is not None
            next_prefix = prefix + ("    " if is_last else "│   ")
            lines.extend(_render_tree_children(child_node, next_prefix))
        else:
            lines.append(f"{prefix}{connector}{name}{suffix}")
    return lines


def render_manifest_tree(
    manifest: ParsedManifest,
    *,
    models_root: Path | str = "/mnt/modelsext/models",
    datasets_root: Path | str | None = None,
    category_dirs: dict[str, Path] | None = None,
) -> str:
    """Render a dry-run folder structure tree showing where manifest entries will download."""
    models_root_path = Path(models_root)
    datasets_root_path = (
        Path(datasets_root) if datasets_root is not None else models_root_path.parent / "datasets"
    )

    if not manifest.entries:
        return "(no download entries)"

    trees: dict[Path, _TreeNode] = {}
    root_annotations: dict[Path, list[str]] = {}

    for entry in manifest.entries:
        tree_root, dir_parts, leaf_file, annotation = _resolve_entry_tree_location(
            entry,
            models_root=models_root_path,
            datasets_root=datasets_root_path,
            category_dirs=category_dirs,
        )
        root_node = trees.setdefault(tree_root, _TreeNode())

        if leaf_file is not None:
            cursor = root_node
            for part in dir_parts:
                cursor = cursor.dirs.setdefault(part, _TreeNode())
            cursor.files.append((leaf_file, annotation))
        elif dir_parts:
            cursor = root_node
            for part in dir_parts[:-1]:
                cursor = cursor.dirs.setdefault(part, _TreeNode())
            leaf_dir = dir_parts[-1]
            cursor.dirs.setdefault(leaf_dir, _TreeNode())
            if annotation:
                cursor.dir_annotations.setdefault(leaf_dir, []).append(annotation)
        elif annotation:
            root_annotations.setdefault(tree_root, []).append(annotation)

    ordered_roots: list[Path] = []
    if models_root_path in trees:
        ordered_roots.append(models_root_path)
    extra_roots = sorted(
        (r for r in trees if r not in {models_root_path, datasets_root_path}),
        key=str,
    )
    ordered_roots.extend(extra_roots)
    if datasets_root_path in trees and datasets_root_path not in ordered_roots:
        ordered_roots.append(datasets_root_path)

    blocks: list[str] = []
    for tree_root in ordered_roots:
        anns = root_annotations.get(tree_root, [])
        ann_str = f"  {' '.join(anns)}" if anns else ""
        root_label = str(tree_root).rstrip("/") or "/"
        header = f"{root_label}/{ann_str}" if root_label != "/" else f"/{ann_str}"
        block_lines = [header]
        block_lines.extend(_render_tree_children(trees[tree_root]))
        blocks.append("\n".join(block_lines))

    return "\n\n".join(blocks)


def render_dw_script(
    manifest: ParsedManifest,
    *,
    models_root: Path | str = "/mnt/modelsext/models",
    datasets_root: Path | str | None = None,
    category_dirs: dict[str, Path] | None = None,
    session_name: str = "hf_downloads",
    umount: bool = False,
    shutdown: bool = False,
    umount_target: Path | str | None = None,
) -> str:
    """Render a complete bash download script from a parsed manifest."""
    quoted_session = shell_quote(session_name)
    models_root_path = Path(models_root)
    quoted_root = shell_quote(str(models_root_path))
    default_sibling_datasets = models_root_path.parent / "datasets"
    datasets_root_path = (
        Path(datasets_root) if datasets_root is not None else default_sibling_datasets
    )
    has_dataset_entries = any(e.storage == "datasets" for e in manifest.entries)
    default_auto_umount = "1" if umount else "0"
    default_auto_shutdown = "1" if shutdown else "0"
    default_umount_target = (
        shell_quote(str(Path(umount_target))) if umount_target is not None else "''"
    )
    source_comment = (
        f"# Generated by modelmanage from {manifest.source_path.name}"
        if manifest.source_path
        else "# Generated by modelmanage"
    )

    path_lines: list[str] = [
        f"DEFAULT_MODELS_ROOT={quoted_root}",
        'MODELS_ROOT="${MODELS_ROOT:-$DEFAULT_MODELS_ROOT}"',
    ]
    if datasets_root_path == default_sibling_datasets:
        path_lines.append('DATASETS_ROOT="${DATASETS_ROOT:-$(dirname "$MODELS_ROOT")/datasets}"')
    else:
        path_lines.append(f"DEFAULT_DATASETS_ROOT={shell_quote(str(datasets_root_path))}")
        path_lines.append('DATASETS_ROOT="${DATASETS_ROOT:-$DEFAULT_DATASETS_ROOT}"')
    path_lines.append('mkdir -p "$MODELS_ROOT"')
    if has_dataset_entries:
        path_lines.append('mkdir -p "$DATASETS_ROOT"')
    path_lines.append('cd "$MODELS_ROOT" || exit 1')

    out: list[str] = [
        "#!/usr/bin/env bash",
        source_comment,
        "",
        "set -u",
        "set -o pipefail",
        "",
        "# ==========================================",
        "# POST-DOWNLOAD OPTIONS",
        "# ==========================================",
        f"DEFAULT_AUTO_UMOUNT={default_auto_umount}",
        f"DEFAULT_AUTO_SHUTDOWN={default_auto_shutdown}",
        f"DEFAULT_UMOUNT_TARGET={default_umount_target}",
        'AUTO_UMOUNT="${AUTO_UMOUNT:-$DEFAULT_AUTO_UMOUNT}"',
        'AUTO_SHUTDOWN="${AUTO_SHUTDOWN:-$DEFAULT_AUTO_SHUTDOWN}"',
        'UMOUNT_TARGET="${UMOUNT_TARGET:-$DEFAULT_UMOUNT_TARGET}"',
        "",
        'while [ "$#" -gt 0 ]; do',
        '    case "$1" in',
        "        --umount)",
        "            AUTO_UMOUNT=1",
        "            ;;",
        "        --no-umount)",
        "            AUTO_UMOUNT=0",
        "            ;;",
        "        --shutdown)",
        "            AUTO_SHUTDOWN=1",
        "            ;;",
        "        --no-shutdown)",
        "            AUTO_SHUTDOWN=0",
        "            ;;",
        "        --umount-target)",
        "            shift",
        '            if [ "$#" -eq 0 ]; then',
        '                echo "ERROR: --umount-target requires a path argument" >&2',
        "                exit 2",
        "            fi",
        '            UMOUNT_TARGET="$1"',
        "            ;;",
        "        -h|--help)",
        '            echo "Usage: $0 [--umount|--no-umount] [--shutdown|--no-shutdown] [--umount-target PATH]"',
        "            exit 0",
        "            ;;",
        "        *)",
        '            echo "ERROR: Unknown option: $1" >&2',
        '            echo "Usage: $0 [--umount|--no-umount] [--shutdown|--no-shutdown] [--umount-target PATH]" >&2',
        "            exit 2",
        "            ;;",
        "    esac",
        "    shift",
        "done",
        "",
        "# ==========================================",
        "# TMUX ENFORCEMENT",
        "# ==========================================",
        f"SESSION_NAME={quoted_session}",
        'if [ -z "${TMUX:-}" ]; then',
        '    echo "Not running in tmux. Starting a background tmux session named \'$SESSION_NAME\'..."',
        '    SCRIPT_PATH="$(realpath "$0")"',
        "",
        '    if tmux has-session -t "$SESSION_NAME" 2>/dev/null; then',
        '        echo "tmux session $SESSION_NAME already exists."',
        '        echo "Attach with: tmux attach -t $SESSION_NAME"',
        "        exit 1",
        "    fi",
        "",
        '    tmux new-session -d -s "$SESSION_NAME" \\',
        "        env \\",
        '        "AUTO_UMOUNT=$AUTO_UMOUNT" \\',
        '        "AUTO_SHUTDOWN=$AUTO_SHUTDOWN" \\',
        '        "UMOUNT_TARGET=$UMOUNT_TARGET" \\',
        '        "MODELS_ROOT=${MODELS_ROOT:-}" \\',
        '        "DATASETS_ROOT=${DATASETS_ROOT:-}" \\',
        '        bash "$SCRIPT_PATH"',
        "",
        '    echo "Downloads have started in the background."',
        '    echo "To view progress, run: tmux attach -t $SESSION_NAME"',
        "    exit 0",
        "fi",
        "",
        "# ==========================================",
        "# PATHS",
        "# ==========================================",
        *path_lines,
        "",
        "# ==========================================",
        "# HUGGING FACE AUTH",
        "# ==========================================",
        "",
        "# Priority:",
        "#   1. HF_TOKEN",
        "#   2. HUGGING_FACE_HUB_TOKEN",
        "#   3. HF_TOKEN_PATH",
        "#   4. $HF_HOME/token",
        "#   5. ~/.cache/huggingface/token",
        "",
        'HF_TOKEN_VALUE="${HF_TOKEN:-}"',
        "",
        'if [ -z "$HF_TOKEN_VALUE" ]; then',
        '    HF_TOKEN_VALUE="${HUGGING_FACE_HUB_TOKEN:-}"',
        "fi",
        "",
        'if [ -z "$HF_TOKEN_VALUE" ]; then',
        '    if [ -n "${HF_TOKEN_PATH:-}" ] && [ -f "$HF_TOKEN_PATH" ]; then',
        '        HF_TOKEN_VALUE="$(tr -d \'\\r\\n\' < "$HF_TOKEN_PATH")"',
        "    fi",
        "fi",
        "",
        'if [ -z "$HF_TOKEN_VALUE" ]; then',
        '    HF_HOME_DIR="${HF_HOME:-$HOME/.cache/huggingface}"',
        '    if [ -f "$HF_HOME_DIR/token" ]; then',
        '        HF_TOKEN_VALUE="$(tr -d \'\\r\\n\' < "$HF_HOME_DIR/token")"',
        "    fi",
        "fi",
        "",
        "HF_AUTH_ARGS=()",
        'if [ -n "$HF_TOKEN_VALUE" ]; then',
        '    HF_AUTH_ARGS=(--header="Authorization: Bearer ${HF_TOKEN_VALUE}")',
        "fi",
        "",
        "# ==========================================",
        "# ARIA2 DOWNLOAD FUNCTION",
        "# ==========================================",
        "",
        "aria2_download() {",
        '    local url="$1"',
        '    local output_dir="$2"',
        '    local output_name="$3"',
        "",
        '    mkdir -p "$output_dir"',
        "",
        "    local auth_args=()",
        '    case "$url" in',
        "        https://huggingface.co/*)",
        '            if [ "${#HF_AUTH_ARGS[@]}" -gt 0 ]; then',
        '                auth_args=("${HF_AUTH_ARGS[@]}")',
        "            fi",
        "            ;;",
        "    esac",
        "",
        "    echo",
        '    echo "=================================================="',
        '    echo "Downloading: $output_name"',
        '    echo "Destination: $output_dir"',
        '    echo "=================================================="',
        "",
        "    aria2c \\",
        "        --continue=true \\",
        "        --max-connection-per-server=16 \\",
        "        --split=16 \\",
        "        --min-split-size=16M \\",
        "        --file-allocation=none \\",
        "        --auto-file-renaming=false \\",
        "        --allow-overwrite=false \\",
        "        --max-tries=0 \\",
        "        --retry-wait=5 \\",
        "        --connect-timeout=30 \\",
        "        --timeout=60 \\",
        "        --summary-interval=5 \\",
        "        --console-log-level=notice \\",
        '        "${auth_args[@]}" \\',
        '        --dir="$output_dir" \\',
        '        --out="$output_name" \\',
        '        "$url"',
        "",
        "    local rc=$?",
        "",
        "    if [ $rc -ne 0 ]; then",
        '        echo "ERROR: aria2c failed for $output_name (exit $rc)" >&2',
        "        return $rc",
        "    fi",
        "}",
        "",
        "# ==========================================",
        "# DOWNLOAD COMMANDS",
        "# ==========================================",
        "",
    ]

    for warning in manifest.warnings:
        out.append(f"# WARNING (line {warning.line_number}): {warning.message}")
    if manifest.warnings:
        out.append("")

    for entry in manifest.entries:
        out.extend(_render_entry_commands(entry, category_dirs=category_dirs))
        out.append("")

    out.extend(
        [
            "# ==========================================",
            "# GRACEFUL UMOUNT & SHUTDOWN",
            "# ==========================================",
            "resolve_umount_target() {",
            '    if [ -n "$UMOUNT_TARGET" ]; then',
            '        printf \'%s\\n\' "$UMOUNT_TARGET"',
            "        return 0",
            "    fi",
            "    if command -v findmnt >/dev/null 2>&1; then",
            "        local detected",
            '        detected="$(findmnt -n -o TARGET -T "$MODELS_ROOT" 2>/dev/null || true)"',
            '        if [ -n "$detected" ]; then',
            '            printf \'%s\\n\' "$detected"',
            "            return 0",
            "        fi",
            "    fi",
            '    printf \'%s\\n\' "$MODELS_ROOT"',
            "}",
            "",
            "graceful_umount() {",
            "    local target",
            '    target="$(resolve_umount_target)"',
            "",
            '    if [ -z "$target" ] || [ "$target" = "/" ]; then',
            '        echo "WARNING: Refusing to unmount \'${target:-<empty>}\' (not a separate mountpoint)." >&2',
            "        return 1",
            "    fi",
            "",
            "    # Leave the mountpoint so this shell does not keep it busy.",
            "    cd / || true",
            "    sync",
            "",
            '    if command -v mountpoint >/dev/null 2>&1 && ! mountpoint -q "$target"; then',
            '        echo "Mount target \'$target\' is already unmounted."',
            "        return 0",
            "    fi",
            "",
            "    local umount_cmd=(sudo umount)",
            '    if [ "$(id -u)" -eq 0 ]; then',
            "        umount_cmd=(umount)",
            "    fi",
            "",
            '    echo "Unmounting $target..."',
            "    local attempt",
            "    for attempt in 1 2 3; do",
            "        sync",
            '        if "${umount_cmd[@]}" "$target"; then',
            '            echo "Successfully unmounted $target."',
            "            return 0",
            "        fi",
            '        if [ "$attempt" -lt 3 ]; then',
            '            echo "Unmount attempt $attempt failed (target may be busy); retrying in 5s..." >&2',
            "            sleep 5",
            "        fi",
            "    done",
            "",
            '    echo "ERROR: Failed to unmount $target after 3 attempts (target busy or sudo failed)." >&2',
            "    return 1",
            "}",
            "",
            "graceful_shutdown() {",
            "    local shutdown_cmd=(sudo shutdown -h now)",
            '    if [ "$(id -u)" -eq 0 ]; then',
            "        shutdown_cmd=(shutdown -h now)",
            "    fi",
            "",
            "    cd / || true",
            "    sync",
            '    echo "Shutting down in 10 seconds (press Ctrl+C to cancel)..."',
            "    sleep 10",
            '    "${shutdown_cmd[@]}"',
            "}",
            "",
            "# ==========================================",
            "# COMPLETE",
            "# ==========================================",
            "echo",
            'echo "All download commands have completed."',
            "",
            "UMOUNT_OK=1",
            'if [ "$AUTO_UMOUNT" = "1" ]; then',
            "    if ! graceful_umount; then",
            "        UMOUNT_OK=0",
            "    fi",
            "fi",
            "",
            'if [ "$AUTO_SHUTDOWN" = "1" ]; then',
            '    if [ "$UMOUNT_OK" -ne 1 ]; then',
            '        echo "ERROR: Skipping shutdown because unmount failed." >&2',
            '        echo "Keeping tmux window open for 10 seconds..."',
            "        sleep 10",
            "        exit 1",
            "    fi",
            "    graceful_shutdown",
            "else",
            '    echo "Keeping tmux window open for 10 seconds..."',
            "    sleep 10",
            "    # Optional manual actions (or pass --umount / --shutdown, or set AUTO_UMOUNT=1 / AUTO_SHUTDOWN=1):",
            f"    # graceful_umount    # cd / && sync && sudo umount <mountpoint of {models_root_path}>",
            "    # graceful_shutdown  # cd / && sync && sleep 10 && sudo shutdown -h now",
            '    if [ "$UMOUNT_OK" -ne 1 ]; then',
            "        exit 1",
            "    fi",
            "fi",
            "",
        ]
    )
    return "\n".join(out)


def generate_dw_file(
    input_path: Path,
    *,
    dws_dir: Path,
    models_root: Path,
    datasets_root: Path | None = None,
    category_dirs: dict[str, Path] | None = None,
    output_path: Path | None = None,
    output_dir: Path | None = None,
    number: int | None = None,
    session_name: str | None = None,
    umount: bool = False,
    shutdown: bool = False,
    umount_target: Path | str | None = None,
    force: bool = False,
    stdout_only: bool = False,
) -> GeneratedScript:
    """Parse `input_path` and generate a `dw<X>.sh` script."""
    manifest = parse_manifest_file(input_path)

    script_num: int | None = number
    resolved_output: Path | None = None

    if not stdout_only:
        if output_path is not None:
            resolved_output = path_resolve(output_path.expanduser())
            match = DW_FILE_RE.match(resolved_output.name)
            if match and script_num is None:
                script_num = int(match.group(1))
        else:
            target_dir = path_resolve((output_dir or dws_dir).expanduser())
            target_dir.mkdir(parents=True, exist_ok=True)
            if script_num is None:
                script_num = next_dw_number(dws_dir, target_dir)
            if script_num <= 0:
                raise ValueError(f"dw script number must be positive, got {script_num}")
            resolved_output = target_dir / f"dw{script_num}.sh"

        if path_exists(resolved_output) and not force:
            raise FileExistsError(
                f"{resolved_output} already exists (pass --force to overwrite)"
            )

    if session_name is None:
        effective_session = f"dw{script_num}" if script_num is not None else "hf_downloads"
    else:
        effective_session = session_name

    content = render_dw_script(
        manifest,
        models_root=models_root,
        datasets_root=datasets_root,
        category_dirs=category_dirs,
        session_name=effective_session,
        umount=umount,
        shutdown=shutdown,
        umount_target=umount_target,
    )

    if resolved_output is not None:
        resolved_output.parent.mkdir(parents=True, exist_ok=True)
        resolved_output.write_text(content, encoding="utf-8")
        mode = resolved_output.stat().st_mode
        os.chmod(resolved_output, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return GeneratedScript(
        output_path=resolved_output,
        script_number=script_num,
        session_name=effective_session,
        manifest=manifest,
        content=content,
    )
