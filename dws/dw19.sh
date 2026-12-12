#!/usr/bin/env bash

set -u
set -o pipefail

# ==========================================
# TMUX ENFORCEMENT
# ==========================================
if [ -z "${TMUX:-}" ]; then
    echo "Not running in tmux. Starting a background tmux session named 'hf_downloads'..."
    SCRIPT_PATH="$(realpath "$0")"

    if tmux has-session -t hf_downloads 2>/dev/null; then
        echo "tmux session hf_downloads already exists."
        echo "Attach with: tmux attach -t hf_downloads"
        exit 1
    fi

    tmux new-session -d -s hf_downloads "bash \"$SCRIPT_PATH\""

    echo "Downloads have started in the background."
    echo "To view progress, run: tmux attach -t hf_downloads"
    exit 0
fi

# ==========================================
# PATHS
# ==========================================
MODELS_ROOT="/mnt/modelsext/models"
mkdir -p "$MODELS_ROOT"
cd "$MODELS_ROOT" || exit 1

# ==========================================
# HUGGING FACE AUTH
# ==========================================

# Priority:
#   1. HF_TOKEN
#   2. HUGGING_FACE_HUB_TOKEN
#   3. HF_TOKEN_PATH
#   4. $HF_HOME/token
#   5. ~/.cache/huggingface/token

HF_TOKEN_VALUE="${HF_TOKEN:-}"

if [ -z "$HF_TOKEN_VALUE" ]; then
    HF_TOKEN_VALUE="${HUGGING_FACE_HUB_TOKEN:-}"
fi

if [ -z "$HF_TOKEN_VALUE" ]; then
    if [ -n "${HF_TOKEN_PATH:-}" ] && [ -f "$HF_TOKEN_PATH" ]; then
        HF_TOKEN_VALUE="$(tr -d '\r\n' < "$HF_TOKEN_PATH")"
    fi
fi

if [ -z "$HF_TOKEN_VALUE" ]; then
    HF_HOME_DIR="${HF_HOME:-$HOME/.cache/huggingface}"
    if [ -f "$HF_HOME_DIR/token" ]; then
        HF_TOKEN_VALUE="$(tr -d '\r\n' < "$HF_HOME_DIR/token")"
    fi
fi

HF_AUTH_ARGS=()
if [ -n "$HF_TOKEN_VALUE" ]; then
    HF_AUTH_ARGS=(--header="Authorization: Bearer ${HF_TOKEN_VALUE}")
fi

# ==========================================
# ARIA2 DOWNLOAD FUNCTION
# ==========================================

aria2_download() {
    local url="$1"
    local output_dir="$2"
    local output_name="$3"

    mkdir -p "$output_dir"

    local auth_args=()
    case "$url" in
        https://huggingface.co/*)
            if [ "${#HF_AUTH_ARGS[@]}" -gt 0 ]; then
                auth_args=("${HF_AUTH_ARGS[@]}")
            fi
            ;;
    esac

    echo
    echo "=================================================="
    echo "Downloading: $output_name"
    echo "Destination: $output_dir"
    echo "=================================================="

    aria2c \
        --continue=true \
        --max-connection-per-server=16 \
        --split=16 \
        --min-split-size=16M \
        --file-allocation=none \
        --auto-file-renaming=false \
        --allow-overwrite=false \
        --max-tries=0 \
        --retry-wait=5 \
        --connect-timeout=30 \
        --timeout=60 \
        --summary-interval=5 \
        --console-log-level=notice \
        "${auth_args[@]}" \
        --dir="$output_dir" \
        --out="$output_name" \
        "$url"

    local rc=$?

    if [ $rc -ne 0 ]; then
        echo "ERROR: aria2c failed for $output_name (exit $rc)" >&2
        return $rc
    fi
}

# ==========================================
# DOWNLOAD COMMANDS
# ==========================================

aria2_download https://huggingface.co/mitkox/antares-1b-Q8_0-GGUF/resolve/main/antares-1b-q8_0.gguf ./security/Antares-1B antares-1b-q8_0.gguf

aria2_download https://huggingface.co/unsloth/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF/resolve/main/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-UD-Q8_K_XL.gguf ./multimodal/Nemotron-3.5-Lightning-30B-Q8 nvidia-nemotron-3.5-lightning-30b-a3b-ud-Q8_K_XL.gguf

aria2_download https://huggingface.co/unsloth/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-GGUF/resolve/main/README.md ./multimodal/Nemotron-3.5-Lightning-30B-Q8 readme.md

aria2_download https://huggingface.co/unsloth/Muse-Glimmer-30B-GGUF/resolve/main/Muse-Glimmer-30B-UD-Q8_K_XL.gguf ./multimodal/Muse-Glimmer-30B muse-glimmer-30b-ud-Q8_K_XL.gguf

aria2_download https://huggingface.co/unsloth/Muse-Glimmer-30B-GGUF/resolve/main/dflash-kquant.gguf ./multimodal/Muse-Glimmer-30B dflash-kquant.gguf

aria2_download https://huggingface.co/unsloth/Muse-Glimmer-30B-GGUF/resolve/main/README.md ./multimodal/Muse-Glimmer-30B readme.md

aria2_download https://huggingface.co/unsloth/Muse-Glimmer-30B-GGUF/resolve/main/mmproj-Muse-Glimmer-30B-Q8_0.gguf ./multimodal/Muse-Glimmer-30B muse-glimmer-30b-mmproj-Muse-Glimmer-30B-Q8_0.gguf

mkdir -p ./vision/north-micro-vision-instruct
hf download CohereLabs/North-Micro-Vision-Instruct --local-dir ./vision/north-micro-vision-instruct

mkdir -p ./audio/audio8-tts-preview-0.6b
hf download Audio8/Audio8-TTS-Preview-0.6b --local-dir ./audio/audio8-tts-preview-0.6b

aria2_download https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF/resolve/main/Ornith-1.5-35B-Q8_0.gguf ./multimodal/Ornith-1.5-35B-A3B-Q8_0.gguf
# ==========================================
# COMPLETE
# ==========================================
echo
echo "All download commands have completed."
echo "Keeping tmux window open for 10 seconds..."
sleep 10

# umount /dev/sda1
# sleep 10
# shutdown now
