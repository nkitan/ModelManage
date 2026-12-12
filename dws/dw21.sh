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

aria2_download https://huggingface.co/unsloth/Qwen-Image-2.1-GGUF/resolve/main/qwen-image-2.1-Q8_0.gguf ./image qwen-image-2.1-Q8_0.gguf

mkdir -p ./automation/needle/needle3
hf download Cactus-Compute/needle3 --local-dir ./automation/needle/needle3

mkdir -p ./automation/needle
git clone https://github.com/cactus-compute/needle ./automation/needle/needle-git

mkdir -p ./automation/laya/laya
hf download convaiinnovations/laya --local-dir ./automation/laya/laya

mkdir -p ./automation/laya
git clone https://github.com/NandhaKishorM/laya ./automation/laya/laya-git

MODELS_ROOT=/mnt/modelsext/models
cd $MODELS_ROOT

aria2c -c -x 16 -s 16 -o ./multimodal/qwen-3.8/qwen3.8-27b-ud-Q8_K_XL.gguf https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/resolve/main/Qwen3.8-27B-UD-Q8_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-8b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF/resolve/main/granite-4.2-8b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-3b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF/resolve/main/granite-4.2-3b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-30b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-30b-GGUF/resolve/main/granite-4.2-30b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/minicpm5-2b-Q8_0.gguf https://huggingface.co/openbmb/MiniCPM5-2B-GGUF/resolve/main/MiniCPM5-2B-Q8_0.gguf
# Keep tmux window open for 10 seconds after completion to see the final logs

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
