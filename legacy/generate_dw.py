#!/usr/bin/env python3

import os
import shlex
import sys
from urllib.parse import unquote, urlparse

"""
exact HF file       -> aria2c
gated exact HF file -> aria2c + HF token
direct URL          -> aria2c
HF directory        -> hf download
whole HF repo       -> hf download
GitHub repo          -> git clone
"""

DEFAULT_CATEGORY = "text"

# Extensions that strongly indicate an exact file rather than a HF directory.
KNOWN_FILE_EXTENSIONS = {
    ".gguf",
    ".safetensors",
    ".bin",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".model",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".txt",
    ".md",
    ".py",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".mp4",
    ".webm",
    ".jpg",
    ".jpeg",
    ".png",
    ".tokenizer",
    ".tiktoken",
}


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def is_probably_file(path: str) -> bool:
    """
    Determine whether the final component of a Hugging Face shorthand path
    looks like an exact file.

    Examples:
        unsloth/Foo-GGUF/model-Q8_0.gguf       -> True
        Comfy-Org/Foo/vae/model.safetensors    -> True
        AtomicChat/Foo-GGUF/AD-IQ3_M           -> False
    """
    name = path.rsplit("/", 1)[-1].lower()

    for ext in KNOWN_FILE_EXTENSIONS:
        if name.endswith(ext):
            return True

    # Generic fallback for file types not listed above.
    return "." in name


def normalize_filename(filename: str, repo_name: str = "") -> str:
    """
    Preserve the user's previous naming behavior:

    mmproj-BF16.gguf
      -> <repo>-mmproj-BF16.gguf

    Model-Q8_0.gguf
      -> model-Q8_0.gguf

    This lowercases the model portion while preserving the final
    dash-separated quantization suffix.
    """
    filename = unquote(filename)

    if filename.startswith("mmproj"):
        prefix = repo_name.lower().replace("-gguf", "")
        if prefix:
            return f"{prefix}-{filename}"
        return filename

    last_dash = filename.rfind("-")

    if last_dash != -1:
        return filename[:last_dash].lower() + filename[last_dash:]

    return filename.lower()


def get_hf_repo_from_url(url: str) -> str:
    """
    Extract repository name from:
      https://huggingface.co/OWNER/REPO/resolve/main/...
    """
    parsed = urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]

    if parsed.netloc.lower() in {"huggingface.co", "www.huggingface.co"}:
        if len(parts) >= 2:
            return parts[1]

    return ""


def get_filename_from_url(url: str) -> str:
    parsed = urlparse(url)
    return unquote(os.path.basename(parsed.path))


def print_aria2_download(url: str, output_dir: str, filename: str):
    print(
        "aria2_download "
        f"{shell_quote(url)} "
        f"{shell_quote(output_dir)} "
        f"{shell_quote(filename)}"
    )


def main():
    if len(sys.argv) < 2:
        print(
            "Usage: python generate_dw.py <input_file.txt> > dw.sh",
            file=sys.stderr,
        )
        sys.exit(1)

    input_file = sys.argv[1]

    try:
        with open(input_file, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as exc:
        print(f"Failed to read {input_file}: {exc}", file=sys.stderr)
        sys.exit(1)

    current_category = DEFAULT_CATEGORY
    current_subfolder = None

    # ------------------------------------------------------------------
    # Bash header
    # ------------------------------------------------------------------

    print("#!/usr/bin/env bash")
    print()
    print("set -u")
    print("set -o pipefail")
    print()

    # ------------------------------------------------------------------
    # TMUX enforcement
    # ------------------------------------------------------------------

    print("# ==========================================")
    print("# TMUX ENFORCEMENT")
    print("# ==========================================")
    print('if [ -z "${TMUX:-}" ]; then')
    print(
        '    echo "Not running in tmux. Starting a background '
        "tmux session named 'hf_downloads'...\""
    )
    print('    SCRIPT_PATH="$(realpath "$0")"')
    print()
    print("    if tmux has-session -t hf_downloads 2>/dev/null; then")
    print(
        '        echo "tmux session hf_downloads already exists."'
    )
    print(
        '        echo "Attach with: tmux attach -t hf_downloads"'
    )
    print("        exit 1")
    print("    fi")
    print()
    print(
        '    tmux new-session -d -s hf_downloads '
        '"bash \\"$SCRIPT_PATH\\""'
    )
    print()
    print('    echo "Downloads have started in the background."')
    print(
        '    echo "To view progress, run: tmux attach -t hf_downloads"'
    )
    print("    exit 0")
    print("fi")
    print()

    # ------------------------------------------------------------------
    # Paths
    # ------------------------------------------------------------------

    print("# ==========================================")
    print("# PATHS")
    print("# ==========================================")
    print('MODELS_ROOT="/mnt/modelsext/models"')
    print('mkdir -p "$MODELS_ROOT"')
    print('cd "$MODELS_ROOT" || exit 1')
    print()

    # ------------------------------------------------------------------
    # Hugging Face token discovery
    # ------------------------------------------------------------------

    print("# ==========================================")
    print("# HUGGING FACE AUTH")
    print("# ==========================================")
    print()
    print("# Priority:")
    print("#   1. HF_TOKEN")
    print("#   2. HUGGING_FACE_HUB_TOKEN")
    print("#   3. HF_TOKEN_PATH")
    print("#   4. $HF_HOME/token")
    print("#   5. ~/.cache/huggingface/token")
    print()
    print('HF_TOKEN_VALUE="${HF_TOKEN:-}"')
    print()
    print('if [ -z "$HF_TOKEN_VALUE" ]; then')
    print(
        '    HF_TOKEN_VALUE="${HUGGING_FACE_HUB_TOKEN:-}"'
    )
    print("fi")
    print()
    print('if [ -z "$HF_TOKEN_VALUE" ]; then')
    print('    if [ -n "${HF_TOKEN_PATH:-}" ] && [ -f "$HF_TOKEN_PATH" ]; then')
    print(
        '        HF_TOKEN_VALUE="$(tr -d \'\\r\\n\' < "$HF_TOKEN_PATH")"'
    )
    print("    fi")
    print("fi")
    print()
    print('if [ -z "$HF_TOKEN_VALUE" ]; then')
    print('    HF_HOME_DIR="${HF_HOME:-$HOME/.cache/huggingface}"')
    print('    if [ -f "$HF_HOME_DIR/token" ]; then')
    print(
        '        HF_TOKEN_VALUE="$(tr -d \'\\r\\n\' < "$HF_HOME_DIR/token")"'
    )
    print("    fi")
    print("fi")
    print()
    print("HF_AUTH_ARGS=()")
    print('if [ -n "$HF_TOKEN_VALUE" ]; then')
    print(
        '    HF_AUTH_ARGS=(--header="Authorization: Bearer ${HF_TOKEN_VALUE}")'
    )
    print("fi")
    print()

    # ------------------------------------------------------------------
    # aria2 function
    # ------------------------------------------------------------------

    print("# ==========================================")
    print("# ARIA2 DOWNLOAD FUNCTION")
    print("# ==========================================")
    print()
    print("aria2_download() {")
    print('    local url="$1"')
    print('    local output_dir="$2"')
    print('    local output_name="$3"')
    print()
    print('    mkdir -p "$output_dir"')
    print()
    print("    local auth_args=()")
    print('    case "$url" in')
    print("        https://huggingface.co/*)")
    print(
        '            if [ "${#HF_AUTH_ARGS[@]}" -gt 0 ]; then'
    )
    print('                auth_args=("${HF_AUTH_ARGS[@]}")')
    print("            fi")
    print("            ;;")
    print("    esac")
    print()
    print('    echo')
    print('    echo "=================================================="')
    print('    echo "Downloading: $output_name"')
    print('    echo "Destination: $output_dir"')
    print('    echo "=================================================="')
    print()
    print("    aria2c \\")
    print("        --continue=true \\")
    print("        --max-connection-per-server=16 \\")
    print("        --split=16 \\")
    print("        --min-split-size=16M \\")
    print("        --file-allocation=none \\")
    print("        --auto-file-renaming=false \\")
    print("        --allow-overwrite=false \\")
    print("        --max-tries=0 \\")
    print("        --retry-wait=5 \\")
    print("        --connect-timeout=30 \\")
    print("        --timeout=60 \\")
    print("        --summary-interval=5 \\")
    print("        --console-log-level=notice \\")
    print('        "${auth_args[@]}" \\')
    print('        --dir="$output_dir" \\')
    print('        --out="$output_name" \\')
    print('        "$url"')
    print()
    print("    local rc=$?")
    print()
    print("    if [ $rc -ne 0 ]; then")
    print(
        '        echo "ERROR: aria2c failed for $output_name (exit $rc)" >&2'
    )
    print("        return $rc")
    print("    fi")
    print("}")
    print()

    # ------------------------------------------------------------------
    # Actual downloads
    # ------------------------------------------------------------------

    print("# ==========================================")
    print("# DOWNLOAD COMMANDS")
    print("# ==========================================")
    print()

    for raw_line in lines:
        line = raw_line.strip()

        if not line or line.startswith("#"):
            continue

        # Category:
        #
        # video/MiniMax-H3:
        if line.endswith(":"):
            current_category = line[:-1].strip()
            current_subfolder = None
            continue

        # Optional child directory:
        #
        # -Q8
        if line.startswith("-"):
            current_subfolder = line[1:].strip()
            continue

        base_dir = (
            f"{current_category}/{current_subfolder}"
            if current_subfolder
            else current_category
        )

        # --------------------------------------------------------------
        # Git repositories
        # --------------------------------------------------------------

        if line.endswith(".git") or line.startswith("https://github"):
            repo_name = line.rstrip("/").split("/")[-1]

            if repo_name.endswith(".git"):
                repo_name = repo_name[:-4]

            target = f"./{base_dir}/{repo_name}-git"

            print(f"mkdir -p {shell_quote(f'./{base_dir}')}")
            print(
                f"git clone {shell_quote(line)} {shell_quote(target)}"
            )
            print()
            continue

        # --------------------------------------------------------------
        # Explicit HTTP / HTTPS URL
        # --------------------------------------------------------------

        if line.startswith(("http://", "https://")):
            filename = get_filename_from_url(line)

            if not filename:
                print(
                    f"# WARNING: Could not determine filename: {line}"
                )
                continue

            repo_name = get_hf_repo_from_url(line)

            target_name = normalize_filename(
                filename,
                repo_name=repo_name,
            )

            print_aria2_download(
                line,
                f"./{base_dir}",
                target_name,
            )
            print()
            continue

        # --------------------------------------------------------------
        # Hugging Face shorthand
        # --------------------------------------------------------------

        parts = line.split("/")

        if len(parts) < 2:
            print(
                f"# WARNING: Invalid Hugging Face entry: {line}"
            )
            continue

        repo_id = f"{parts[0]}/{parts[1]}"
        repo_name = parts[1]
        repo_target_dir = repo_name.lower()

        # --------------------------------------------------------------
        # Whole HF repository
        #
        # ATH-MaaS/OvisOCR2
        # --------------------------------------------------------------

        if len(parts) == 2:
            target = f"./{base_dir}/{repo_target_dir}"

            print(f"mkdir -p {shell_quote(target)}")
            print(
                f"hf download {shell_quote(repo_id)} "
                f"--local-dir {shell_quote(target)}"
            )
            print()
            continue

        # Path inside HF repo
        subpath = "/".join(parts[2:])

        # --------------------------------------------------------------
        # Exact HF file -> aria2
        #
        # unsloth/Foo-GGUF/model-Q8_0.gguf
        #
        # becomes:
        #
        # https://huggingface.co/unsloth/Foo-GGUF/
        # resolve/main/model-Q8_0.gguf
        # --------------------------------------------------------------

        if is_probably_file(subpath):
            filename = parts[-1]

            target_name = normalize_filename(
                filename,
                repo_name=repo_name,
            )

            url = (
                f"https://huggingface.co/"
                f"{repo_id}/resolve/main/{subpath}"
            )

            print_aria2_download(
                url,
                f"./{base_dir}",
                target_name,
            )
            print()
            continue

        # --------------------------------------------------------------
        # HF directory/subtree -> hf CLI
        #
        # AtomicChat/Ling-3.0-flash-GGUF/AD-IQ3_M
        # --------------------------------------------------------------

        target = f"./{base_dir}/{repo_target_dir}"

        print(f"mkdir -p {shell_quote(target)}")
        print(
            f"hf download {shell_quote(repo_id)} "
            f'--include {shell_quote(subpath + "/*")} '
            f"--local-dir {shell_quote(target)}"
        )
        print()

    # ------------------------------------------------------------------
    # Footer
    # ------------------------------------------------------------------

    print()
    print("# ==========================================")
    print("# COMPLETE")
    print("# ==========================================")
    print('echo')
    print('echo "All download commands have completed."')
    print('echo "Keeping tmux window open for 10 seconds..."')
    print("sleep 10")
    print()
    print("# umount /dev/sda1")
    print("# sleep 10")
    print("# shutdown now")


if __name__ == "__main__":
    main()
