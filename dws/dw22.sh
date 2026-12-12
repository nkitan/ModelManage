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

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-35B-A3B-gguf/resolve/main/mmproj-model-f16-4x.gguf ./text/MiniCPM-V-4_7 minicpm-v-4.7-35b-a3b-mmproj-model-f16-4x.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-35B-A3B-gguf/resolve/main/dspark-MiniCPM-V-4_7-35B-A3B-F16.gguf ./text/MiniCPM-V-4_7 dspark-minicpm-v-4_7-35b-a3b-F16.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-35B-A3B-gguf/resolve/main/MiniCPM-V-4_7-35B-A3B-Q8_0.gguf ./text/MiniCPM-V-4_7 minicpm-v-4_7-35b-a3b-Q8_0.gguf

aria2_download https://huggingface.co/unsloth/embeddinggemma-2-GGUF/resolve/main/embeddinggemma-2-Q8_0.gguf ./rag/EmbeddingGemma2 embeddinggemma-2-Q8_0.gguf

aria2_download https://huggingface.co/unsloth/embeddinggemma-2-GGUF/resolve/main/mmproj-F16.gguf ./rag/EmbeddingGemma2 embeddinggemma-2-mmproj-F16.gguf

aria2_download https://huggingface.co/ggml-org/Clef-GGUF/resolve/main/Clef-Q8_0.gguf ./decision/Clef clef-Q8_0.gguf

aria2_download https://huggingface.co/ggml-org/Clef-GGUF/resolve/main/mmproj-Clef-BF16.gguf ./decision/Clef clef-mmproj-Clef-BF16.gguf

aria2_download https://huggingface.co/ggml-org/Clef-Flash-GGUF/resolve/main/mmproj-Clef-Flash-BF16.gguf ./decision/Clef-Flash clef-flash-mmproj-Clef-Flash-BF16.gguf

aria2_download https://huggingface.co/ggml-org/Clef-Flash-GGUF/resolve/main/Clef-Flash-Q8_0.gguf ./decision/Clef-Flash clef-flash-Q8_0.gguf

mkdir -p ./decision/laya
hf download convaiinnovations/laya --local-dir ./decision/laya

mkdir -p ./asr/parakeet-redux
hf download moondream/parakeet-redux --local-dir ./asr/parakeet-redux

mkdir -p ./asr/parakeet-tdt-0.6b-v3
hf download nvidia/parakeet-tdt-0.6b-v3 --local-dir ./asr/parakeet-tdt-0.6b-v3

aria2_download https://huggingface.co/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-Coder-GGUF/resolve/main/IQ1_M/Qwen3.8-Flash-Next-GSQ-RCO-IQ1_M-00001-of-00002.gguf ./coder/Qwen-3_8-Flash-Next-Coder qwen3.8-flash-next-gsq-rco-iq1_m-00001-of-00002.gguf

aria2_download https://huggingface.co/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-Coder-GGUF/resolve/main/IQ1_M/Qwen3.8-Flash-Next-GSQ-RCO-IQ1_M-00002-of-00002.gguf ./coder/Qwen-3_8-Flash-Next-Coder qwen3.8-flash-next-gsq-rco-iq1_m-00002-of-00002.gguf

aria2_download https://huggingface.co/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-Coder-GGUF/resolve/main/mmproj-Qwen3.8-Flash-Next-BF16.gguf ./coder/Qwen-3_8-Flash-Next-Coder qwen3.8-flash-next-gsq-rco-coder-mmproj-Qwen3.8-Flash-Next-BF16.gguf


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
