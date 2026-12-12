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

aria2_download https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/resolve/main/mmproj-BF16.gguf ./multimodal/qwen-3.8 qwen3.8-27b-mmproj-BF16.gguf

aria2_download https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_fl2va_pruned-Q8_0.gguf ./video/MiniMax-H3 minimax_h3_fl2va_pruned-Q8_0.gguf

aria2_download https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/minimax_h3_ref2va_pruned-Q8_0.gguf ./video/MiniMax-H3 minimax_h3_ref2va_pruned-Q8_0.gguf

aria2_download https://huggingface.co/unsloth/MiniMax-H3-GGUF/resolve/main/qwen3vl_32b_minimax_h3-Q4_K_M.gguf ./video/MiniMax-H3 qwen3vl_32b_minimax_h3-Q4_K_M.gguf

aria2_download https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors ./video/MiniMax-H3 minimax_h3_video_vae_fp16.safetensors

aria2_download https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors ./video/MiniMax-H3 minimax_h3_audio_vae_fp32.safetensors

aria2_download https://huggingface.co/Abiray/LTX-2.5-Distilled-GGUF/resolve/main/LTX-2.5-Distilled-Q8_0.gguf ./video/LTX-2.5 ltx-2.5-distilled-Q8_0.gguf

aria2_download https://huggingface.co/Lightricks/LTX-2.5/resolve/main/text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors ./video/LTX-2.5 gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors

aria2_download https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-video-vae-bf16.safetensors ./video/LTX-2.5 ltx-2.5-video-vae-bf16.safetensors

aria2_download https://huggingface.co/Lightricks/LTX-2.5/resolve/main/vae/ltx-2.5-audio-vae-bf16.safetensors ./video/LTX-2.5 ltx-2.5-audio-vae-bf16.safetensors

aria2_download https://huggingface.co/Lightricks/LTX-2.5/resolve/main/model_patches/ltx-2.5-duration-head-bf16.safetensors ./video/LTX-2.5 ltx-2.5-duration-head-bf16.safetensors

aria2_download https://huggingface.co/Lightricks/LTX-2.5/resolve/main/latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors ./video/LTX-2.5 ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors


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
