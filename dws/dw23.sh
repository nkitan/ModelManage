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

aria2_download https://huggingface.co/abenzerps/Nex-N2.5-mini-GGUF/resolve/main/Nex-N2.5-mini-Q8_0.gguf ./coder/Nex-N2.5-mini nex-n2.5-mini-Q8_0.gguf

aria2_download https://huggingface.co/abenzerps/Nex-N2.5-mini-GGUF/resolve/main/Nex-N2.5-mini-Q4_K_M.gguf ./coder/Nex-N2.5-mini nex-n2.5-mini-Q4_K_M.gguf

aria2_download https://huggingface.co/abenzerps/Nex-N2.5-mini-GGUF/resolve/main/mmproj-Nex-N2.5-mini-F16.gguf ./coder/Nex-N2.5-mini nex-n2.5-mini-mmproj-Nex-N2.5-mini-F16.gguf

aria2_download https://huggingface.co/JetBrains/Mellum2.1-12B-A2.5B-Thinking-GGUF/resolve/main/Mellum2.1-12B-A2.5B-Thinking-Q8_0.gguf ./coder/mellum-2.1 mellum2.1-12b-a2.5b-thinking-Q8_0.gguf

aria2_download https://huggingface.co/JetBrains/Mellum2.1-12B-A2.5B-Thinking-GGUF/resolve/main/Mellum2.1-12B-A2.5B-Thinking-Q4_K_M.gguf ./coder/mellum-2.1 mellum2.1-12b-a2.5b-thinking-Q4_K_M.gguf

aria2_download https://huggingface.co/yuxinlu1/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-GGUF/resolve/main/gemma4-v2-Q8_0.gguf ./coder/gemma-4-fable5-composer2.5-v2 gemma4-v2-Q8_0.gguf

aria2_download https://huggingface.co/yuxinlu1/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-GGUF/resolve/main/gemma4-v2-Q4_K_M.gguf ./coder/gemma-4-fable5-composer2.5-v2 gemma4-v2-Q4_K_M.gguf

aria2_download https://huggingface.co/yuxinlu1/gemma-4-12B-agentic-fable5-composer2.5-v2-3.5x-tau2-GGUF/resolve/main/MTP/gemma-4-12B-it-MTP-Q8_0.gguf ./coder/gemma-4-fable5-composer2.5-v2 gemma-4-12b-it-mtp-Q8_0.gguf

aria2_download https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/resolve/main/Ornith-1.5-9B-Q8_0.gguf ./coder/Ornith-1.5-9B ornith-1.5-9b-Q8_0.gguf

aria2_download https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/resolve/main/Ornith-1.5-9B-Q4_K_M.gguf ./coder/Ornith-1.5-9B ornith-1.5-9b-Q4_K_M.gguf

aria2_download https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/resolve/main/mmproj-Ornith-1.5-9B-BF16.gguf ./coder/Ornith-1.5-9B ornith-1.5-9b-mmproj-Ornith-1.5-9B-BF16.gguf

aria2_download https://huggingface.co/mradermacher/zeta-2.1-GGUF/resolve/main/zeta-2.1.Q8_0.gguf ./coder/zeta-2.1 zeta-2.1.Q8_0.gguf

aria2_download https://huggingface.co/mradermacher/zeta-2.1-GGUF/resolve/main/zeta-2.1.Q4_K_M.gguf ./coder/zeta-2.1 zeta-2.1.Q4_K_M.gguf

aria2_download https://huggingface.co/Jackrong/Qwopus3.8-27B-Flash-V2-GGUF/resolve/main/Qwopus3.8-27B-Flash-V2-MTP-Q8_0.gguf ./coder/Qwopus3.8-27B qwopus3.8-27b-flash-v2-mtp-Q8_0.gguf

aria2_download https://huggingface.co/Jackrong/Qwopus3.8-27B-Flash-V2-GGUF/resolve/main/Qwopus3.8-27B-Flash-V2-MTP-Q4_K_M.gguf ./coder/Qwopus3.8-27B qwopus3.8-27b-flash-v2-mtp-Q4_K_M.gguf

aria2_download https://huggingface.co/Jackrong/Qwopus3.8-27B-Flash-V2-GGUF/resolve/main/mmproj-F32.gguf ./coder/Qwopus3.8-27B qwopus3.8-27b-flash-v2-mmproj-F32.gguf

#aria2_download https://huggingface.co/Adolphsson/DeepSeek-V4.1-Flash-UNCENSORED-GGUF/resolve/main/DeepSeek-V4.1-Flash-UNCENSORED-Q4_K_M-00001-of-00003.gguf ./coder/DeepSeek-V4.1-Flash deepseek-v4.1-flash-uncensored-q4_k_m-00001-of-00003.gguf

#aria2_download https://huggingface.co/Adolphsson/DeepSeek-V4.1-Flash-UNCENSORED-GGUF/resolve/main/DeepSeek-V4.1-Flash-UNCENSORED-Q4_K_M-00002-of-00003.gguf ./coder/DeepSeek-V4.1-Flash deepseek-v4.1-flash-uncensored-q4_k_m-00002-of-00003.gguf

#aria2_download https://huggingface.co/Adolphsson/DeepSeek-V4.1-Flash-UNCENSORED-GGUF/resolve/main/DeepSeek-V4.1-Flash-UNCENSORED-Q4_K_M-00003-of-00003.gguf ./coder/DeepSeek-V4.1-Flash deepseek-v4.1-flash-uncensored-q4_k_m-00003-of-00003.gguf

aria2_download https://huggingface.co/Adolphsson/DeepSeek-V4.1-Flash-UNCENSORED-GGUF/resolve/main/DeepSeek-V4.1-Flash-mmproj-BF16.gguf ./coder/DeepSeek-V4.1-Flash deepseek-v4.1-flash-mmproj-BF16.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-2B-Distill-GGUF/resolve/main/Qwen3.8-2B-Q8_0.gguf ./multimodal/qwen-3.8-distill qwen3.8-2b-Q8_0.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-2B-Distill-GGUF/resolve/main/Qwen3.8-2B-Q4_K_M.gguf ./multimodal/qwen-3.8-distill qwen3.8-2b-Q4_K_M.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-9B-Distill-GGUF/resolve/main/Qwen3.8-9B-Q8_0.gguf ./multimodal/qwen-3.8-distill qwen3.8-9b-Q8_0.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-9B-Distill-GGUF/resolve/main/Qwen3.8-9B-Q4_K_M.gguf ./multimodal/qwen-3.8-distill qwen3.8-9b-Q4_K_M.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-35B-A3B-Distill-GGUF/resolve/main/Qwen3.8-35B-A3B-Q8_0.gguf ./multimodal/qwen-3.8-distill qwen3.8-35b-a3b-Q8_0.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-35B-A3B-Distill-GGUF/resolve/main/Qwen3.8-35B-A3B-Q4_K_M.gguf ./multimodal/qwen-3.8-distill qwen3.8-35b-a3b-Q4_K_M.gguf

aria2_download https://huggingface.co/empero-ai/Qwen3.8-35B-A3B-Distill-GGUF/resolve/main/mmproj-Qwen3.8-35B-A3B-F16.gguf ./multimodal/qwen-3.8-distill qwen3.8-35b-a3b-distill-mmproj-Qwen3.8-35B-A3B-F16.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-1B-gguf/resolve/main/MiniCPM-V-4_7-1B-Q8_0.gguf ./multimodal/MiniCPM-V-4_7-1B minicpm-v-4_7-1b-Q8_0.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-1B-gguf/resolve/main/MiniCPM-V-4_7-1B-Q4_K_M.gguf ./multimodal/MiniCPM-V-4_7-1B minicpm-v-4_7-1b-Q4_K_M.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-1B-gguf/resolve/main/dspark-MiniCPM-V-4_7-1B-F16.gguf ./multimodal/MiniCPM-V-4_7-1B dspark-minicpm-v-4_7-1b-F16.gguf

aria2_download https://huggingface.co/openbmb/MiniCPM-V-4.7-1B-gguf/resolve/main/mmproj-model-f16-4x.gguf ./multimodal/MiniCPM-V-4_7-1B minicpm-v-4.7-1b-mmproj-model-f16-4x.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-2B-gguf/resolve/main/Ternary-Bonsai-2-2B-PQ2_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-2b-PQ2_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-2B-gguf/resolve/main/Ternary-Bonsai-2-2B-mmproj-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-2b-mmproj-Q8_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-4B-gguf/resolve/main/Ternary-Bonsai-2-4B-PQ2_0-MTP-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-4b-pq2_0-mtp-Q8_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-4B-gguf/resolve/main/Ternary-Bonsai-2-4B-mmproj-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-4b-mmproj-Q8_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-9B-gguf/resolve/main/Ternary-Bonsai-2-9B-PQ2_0-MTP-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-9b-pq2_0-mtp-Q8_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-9B-gguf/resolve/main/Ternary-Bonsai-2-9B-mmproj-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-9b-mmproj-Q8_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-27B-gguf/resolve/main/Ternary-Bonsai-2-27B-PQ2_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-27b-PQ2_0.gguf

aria2_download https://huggingface.co/prism-ml/Ternary-Bonsai-2-27B-gguf/resolve/main/Ternary-Bonsai-2-27B-mmproj-Q8_0.gguf ./text/Ternary-Bonsai-2 ternary-bonsai-2-27b-mmproj-Q8_0.gguf

aria2_download https://huggingface.co/LiquidAI/LFM2.5-24B-A2B-GGUF/resolve/main/LFM2.5-24B-A2B-Q8_0.gguf ./text/LFM-2.5-24B-A2B lfm2.5-24b-a2b-Q8_0.gguf

aria2_download https://huggingface.co/prithivMLmods/inclusionAI-UI-Venus-2-9B-GGUF/resolve/main/UI-Venus-2-9B.BF16.gguf ./ui/UI-Venus-2 ui-venus-2-9B.BF16.gguf

aria2_download https://huggingface.co/prithivMLmods/inclusionAI-UI-Venus-2-9B-GGUF/resolve/main/UI-Venus-2-9B.Q4_K_M.gguf ./ui/UI-Venus-2 ui-venus-2-9B.Q4_K_M.gguf

aria2_download https://huggingface.co/prithivMLmods/inclusionAI-UI-Venus-2-9B-GGUF/resolve/main/UI-Venus-2-9B.mmproj-bf16.gguf ./ui/UI-Venus-2 ui-venus-2-9b.mmproj-bf16.gguf

aria2_download https://huggingface.co/mradermacher/chandra-ocr-2-GGUF/resolve/main/chandra-ocr-2.mmproj-Q8_0.gguf ./ocr chandra-ocr-2.mmproj-Q8_0.gguf

aria2_download https://huggingface.co/ggml-org/Qianfan-OCR-GGUF/resolve/main/mmproj-Qianfan-OCR-Q8_0.gguf ./ocr qianfan-ocr-mmproj-Qianfan-OCR-Q8_0.gguf

aria2_download https://huggingface.co/sahilchachra/Unlimited-OCR-GGUF/resolve/main/mmproj-Unlimited-OCR-F16.gguf ./ocr unlimited-ocr-mmproj-Unlimited-OCR-F16.gguf

mkdir -p ./audio/ibm-granite/granite-speech-4.1-2b-nar
hf download ibm-granite/granite-speech-4.1-2b-nar --local-dir ./audio/ibm-granite/granite-speech-4.1-2b-nar

mkdir -p ./audio/ibm-granite/granite-speech-4.1-2b
hf download ibm-granite/granite-speech-4.1-2b --local-dir ./audio/ibm-granite/granite-speech-4.1-2b

mkdir -p ./embodied/hy-embodied-0.5-x
hf download tencent/HY-Embodied-0.5-X --local-dir ./embodied/hy-embodied-0.5-x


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
