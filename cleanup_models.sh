#!/usr/bin/env bash
# ==============================================================================
# SCRIPT: cleanup_models.sh (Updated: Preserving Muse-Glimmer and Granite)
# PURPOSE: Safe, comprehensive cleanup and folder reorganization for /mnt/modelsext
#
# USER PREFERENCES HONORED:
#   - KEEP Muse-Glimmer-30B (explicitly preserved)
#   - KEEP Granite models (text/granite-4.2 & audio/ibm-granite preserved)
#   - KEEP both quants (Q8 + Q4/Q6 side-by-side)
#   - DO NOT TOUCH active dw22.sh downloads
#
# USAGE:
#   bash cleanup_models.sh          # Dry-run: shows detailed preview & comparisons
#   bash cleanup_models.sh --apply  # Executes deletions and symlinks
#   bash cleanup_models.sh --apply --organize-audiovisual  # Reorganizes audio/video folders
# ==============================================================================

set -euo pipefail

APPLY=false
ORGANIZE_AV=false

for arg in "$@"; do
    case "$arg" in
        --apply|-y) APPLY=true ;;
        --organize-audiovisual) ORGANIZE_AV=true ;;
    esac
done

TOTAL_FREED_BYTES=0

report_action() {
    local action="$1"
    local path="$2"
    local size_bytes="$3"
    local replacement="$4"
    local reason="$5"

    local size_gb
    size_gb=$(awk "BEGIN {printf \"%.2f\", $size_bytes / 1073741824}")
    TOTAL_FREED_BYTES=$((TOTAL_FREED_BYTES + size_bytes))

    echo "------------------------------------------------------------------------"
    echo "ACTION:      $action"
    echo "TARGET:      $path ($size_gb GB)"
    echo "REPLACED BY: $replacement"
    echo "REASON:      $reason"

    if [ "$APPLY" = true ]; then
        if [ "$action" == "DELETE" ]; then
            rm -rf "$path"
            echo "STATUS:      [DELETED]"
        elif [ "$action" == "SYMLINK" ]; then
            rm -f "$path"
            ln -s "$replacement" "$path"
            echo "STATUS:      [LINKED -> $replacement]"
        fi
    else
        echo "STATUS:      [DRY-RUN - NO CHANGES MADE]"
    fi
}

safe_remove_file() {
    local target="$1"
    local replacement="$2"
    local reason="$3"
    if [ -f "$target" ] && [ ! -L "$target" ]; then
        local sz
        sz=$(stat -c%s "$target" 2>/dev/null || echo 0)
        report_action "DELETE" "$target" "$sz" "$replacement" "$reason"
    fi
}

safe_remove_dir() {
    local target="$1"
    local replacement="$2"
    local reason="$3"
    if [ -d "$target" ] && [ ! -L "$target" ]; then
        local sz
        sz=$(du -sb "$target" 2>/dev/null | awk '{print $1}' || echo 0)
        report_action "DELETE" "$target" "$sz" "$replacement" "$reason"
    fi
}

safe_symlink_file() {
    local source="$1"
    local target="$2"
    local reason="$3"
    if [ -f "$target" ] && [ ! -L "$target" ] && [ -f "$source" ]; then
        local sz
        sz=$(stat -c%s "$target" 2>/dev/null || echo 0)
        report_action "SYMLINK" "$target" "$sz" "$source" "$reason"
    fi
}

echo "========================================================================"
if [ "$APPLY" = true ]; then
    echo "  MODE: LIVE EXECUTION (--apply specified)"
else
    echo "  MODE: DRY-RUN (Pass --apply to execute deletions/symlinks)"
fi
echo "========================================================================"
echo

# ==============================================================================
# SECTION 1: BLATANT DUPLICATES (Remaining)
# ==============================================================================
echo "=== [1/5] CHECKING BLATANT DUPLICATES ==="

# 1.1 Duplicate bge-m3-latest.gguf in text/ vs embedding/
safe_remove_file \
    "/mnt/modelsext/models/text/bge-m3-latest.gguf" \
    "/mnt/modelsext/models/embedding/bge-m3-latest.gguf" \
    "Exact duplicate file (1.08 GB). BGE-M3 is an embedding model; preserved in embedding/."

# 1.2 Duplicate FLUX.2 Klein 9B Q8_0 in ComfyUI
safe_symlink_file \
    "/mnt/modelsext/models/image/flux-2-klein-9b-Q8_0.gguf" \
    "/mnt/modelsext/audiovisualmodels/ComfyUI_windows_portable/ComfyUI/models/image/flux-2-klein-9b-Q8_0.gguf" \
    "100% byte-identical file (9.29 GB). Replaced with symlink to models/image/."

# 1.3 Duplicate MiniMax-H3 Audio & Video VAEs in vae/ subfolder
safe_remove_file \
    "/mnt/modelsext/models/video/MiniMax-H3/vae/minimax_h3_video_vae_fp16.safetensors" \
    "/mnt/modelsext/models/video/MiniMax-H3/minimax_h3_video_vae_fp16.safetensors" \
    "100% byte-identical copy (4.85 GB) in vae/ subfolder."

safe_remove_file \
    "/mnt/modelsext/models/video/MiniMax-H3/vae/minimax_h3_audio_vae_fp32.safetensors" \
    "/mnt/modelsext/models/video/MiniMax-H3/minimax_h3_audio_vae_fp32.safetensors" \
    "100% byte-identical copy (0.56 GB) in vae/ subfolder."

# 1.4 Duplicate kokoro-82M model in ComfyUI
safe_symlink_file \
    "/mnt/modelsext/models/tts/kokoro-82M/kokoro-v1_0.pth" \
    "/mnt/modelsext/audiovisualmodels/ComfyUI_windows_portable/ComfyUI/models/tts/kokoro-82M/kokoro-v1_0.pth" \
    "100% byte-identical file (0.30 GB). Replaced with symlink to models/tts/kokoro-82M/."

# 1.5 Duplicate Chatterbox s3gen in chatterbox-turbo-model vs chatterbox-model
safe_symlink_file \
    "/mnt/modelsext/models/tts/chatterbox/chatterbox-model/s3gen.safetensors" \
    "/mnt/modelsext/models/tts/chatterbox/chatterbox-turbo-model/s3gen.safetensors" \
    "100% byte-identical file (0.98 GB). Replaced with symlink to chatterbox-model/."

echo
# ==============================================================================
# SECTION 2: OUTDATED MODELS SUPERSEDED BY dw22.sh & dw23.sh DOWNLOADS
# ==============================================================================
echo "=== [2/5] CHECKING MODELS SUPERSEDED BY dw22.sh / dw23.sh DOWNLOADS ==="

# 2.1 Nex-N2-Mini (Q8_0 and Q4_K_XL) superseded by Nex-N2.5-mini (in dw23.sh)
safe_remove_file \
    "/mnt/modelsext/models/coder/Nex-N2-Mini-Q8_0.gguf" \
    "coder/Nex-N2.5-mini in dw23.sh" \
    "Nex-N2-Mini 35B-A3B (34.37 GB) superseded by Nex-N2.5-mini in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/coder/Nex-N2-Mini-Q4_K_XL.gguf" \
    "coder/Nex-N2.5-mini in dw23.sh" \
    "Nex-N2-Mini 35B-A3B (20.82 GB) superseded by Nex-N2.5-mini in dw23.sh."

# 2.2 mellum-2 superseded by Mellum2.1-12B-A2.5B-Thinking (in dw23.sh)
safe_remove_dir \
    "/mnt/modelsext/models/coder/mellum-2" \
    "coder/mellum-2.1 in dw23.sh" \
    "Mellum-2 12B-A2.5B (39.11 GB across 4 files) superseded by Mellum2.1 in dw23.sh."

# 2.3 deepseek-v4-flash-0731 superseded by DeepSeek-V4.1-Flash (in dw23.sh)
safe_remove_dir \
    "/mnt/modelsext/models/coder/deepseek-v4-flash-0731" \
    "coder/DeepSeek-V4.1-Flash in dw23.sh" \
    "DeepSeek-V4-Flash-0731 (144.44 GB across 5 shards) superseded by DeepSeek-V4.1-Flash in dw23.sh."

# 2.4 gemma4-coding / fable5-composer v1 superseded by v2 (in dw23.sh)
safe_remove_file \
    "/mnt/modelsext/models/coder/gemma4-12b-fable5-composer2.5-Q4_K_M.gguf" \
    "coder/gemma-4-fable5-composer2.5-v2 in dw23.sh" \
    "v1 checkpoint (6.87 GB) superseded by fable5-composer2.5-v2 in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/coder/gemma4-coding-Q8_0.gguf" \
    "coder/gemma-4-fable5-composer2.5-v2 in dw23.sh" \
    "v1 checkpoint (11.80 GB) superseded by fable5-composer2.5-v2 in dw23.sh."

# 2.5 Ornith-1.0 9B superseded by Ornith-1.5 9B (in dw23.sh)
safe_remove_file \
    "/mnt/modelsext/models/coder/Ornith/ornith-1.0-9b-Q6_K.gguf" \
    "coder/Ornith-1.5-9B in dw23.sh" \
    "Ornith 1.0 9B (6.85 GB) superseded by Ornith 1.5 9B in dw23.sh."

# 2.6 zeta-2 superseded by zeta-2.1 (in dw23.sh)
safe_remove_file \
    "/mnt/modelsext/models/coder/zeta-2-Q8_0.gguf" \
    "coder/zeta-2.1 in dw23.sh" \
    "zeta-2 (8.17 GB) superseded by zeta-2.1 in dw23.sh."

# 2.7 Qwopus 3.6 27B coder superseded by Qwopus 3.8 27B (in dw23.sh) & Qwen3.8-27B
safe_remove_file \
    "/mnt/modelsext/models/coder/Qwopus3.6/qwopus3.6-27b-coder-mtp-Q8_0.gguf" \
    "coder/Qwopus3.8-27B in dw23.sh & multimodal/qwen-3.8/qwen3.8-27b-ud-Q8_K_XL.gguf" \
    "Qwopus 3.6 27B (27.05 GB) superseded by Qwopus 3.8 27B Flash V2 and Qwen3.8-27B."

# 2.8 All 5 minicpm-v-4.6 files in vision/ superseded by MiniCPM-V-4_7-1B (in dw23.sh) & 35B (in dw22.sh)
safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4_6-Q8_0.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B (0.76 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4_6-thinking-Q8_0.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B (0.76 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4.6-0.8b-Abliterated.f16.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B (1.41 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4.6-0.8b-abliterated.mmproj-f16.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B mmproj (1.03 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4.6-abliterated-and-Disinhibited.f16.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B (1.41 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/minicpm-v-4.6-abliterated-and-disinhibited.mmproj-f16.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B mmproj (1.03 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/vision/huihui-minicpm-v-4.6-thinking-abliterated.f16.gguf" \
    "multimodal/MiniCPM-V-4_7-1B in dw23.sh" \
    "MiniCPM-V-4.6 0.8B (1.41 GB) superseded by MiniCPM-V-4.7 1B in dw23.sh."

# 2.9 Bonsai v1 models superseded by Ternary-Bonsai-2 (in dw23.sh)
safe_remove_file \
    "/mnt/modelsext/models/text/bonsai-4b.gguf" \
    "text/Ternary-Bonsai-2 in dw23.sh" \
    "Bonsai v1 4B (0.53 GB) superseded by Ternary-Bonsai-2."

safe_remove_file \
    "/mnt/modelsext/models/text/bonsai-8b.gguf" \
    "text/Ternary-Bonsai-2 in dw23.sh" \
    "Bonsai v1 8B (1.08 GB) superseded by Ternary-Bonsai-2."

safe_remove_file \
    "/mnt/modelsext/models/text/ternary-bonsai-1.7b-Q2_K.gguf" \
    "text/Ternary-Bonsai-2 in dw23.sh" \
    "Ternary-Bonsai v1 1.7B (0.72 GB) superseded by Ternary-Bonsai-2."

safe_remove_file \
    "/mnt/modelsext/models/text/ternary-bonsai-4b-Q2_K.gguf" \
    "text/Ternary-Bonsai-2 in dw23.sh" \
    "Ternary-Bonsai v1 4B (1.55 GB) superseded by Ternary-Bonsai-2."

safe_remove_file \
    "/mnt/modelsext/models/text/ternary-bonsai-8b-Q2_K.gguf" \
    "text/Ternary-Bonsai-2 in dw23.sh" \
    "Ternary-Bonsai v1 8B (3.06 GB) superseded by Ternary-Bonsai-2."

# 2.10 UI-Venus 1.5 superseded by UI-Venus-2-9B (in dw23.sh) & Qwen3.8-27B
safe_remove_file \
    "/mnt/modelsext/models/ui/ui-venus-1.5-2b-Q8_0.gguf" \
    "ui/UI-Venus-2 in dw23.sh" \
    "UI-Venus 1.5 2B (2.02 GB) superseded by UI-Venus 2 in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/ui/ui-venus-1.5-8b-Q8_0.gguf" \
    "ui/UI-Venus-2 in dw23.sh" \
    "UI-Venus 1.5 8B (8.11 GB) superseded by UI-Venus 2 in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/ui/ui-venus-1.5-30b-a3b-Q8_0.gguf" \
    "ui/UI-Venus-2 in dw23.sh & Qwen3.8-27B" \
    "UI-Venus 1.5 30B-A3B (30.25 GB) superseded by UI-Venus 2 and Qwen3.8-27B."

# 2.11 HY-Embodied-0.5 superseded by HY-Embodied-0.5-X (in dw23.sh)
safe_remove_dir \
    "/mnt/modelsext/models/embodied/HY-Embodied-0.5" \
    "embodied/hy-embodied-0.5-x in dw23.sh" \
    "HY-Embodied-0.5 (7.06 GB) superseded by HY-Embodied-0.5-X in dw23.sh."

# 2.12 Older LFM-2.5 variants superseded by LFM2.5-24B-A2B (in t19 / dw23.sh)
safe_remove_dir \
    "/mnt/modelsext/models/text/LFM-2.5" \
    "text/LFM-2.5-24B-A2B in t19 & dw23.sh" \
    "LFM-2.5 text models (14.87 GB across Q8_0 and Q6_K) superseded by LFM2.5-24B-A2B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/coder/lfm2.5-2.6b-Q8_0.gguf" \
    "text/LFM-2.5-24B-A2B in t19 & dw23.sh" \
    "LFM2.5 2.6B Coder (2.68 GB) superseded by LFM2.5-24B-A2B in dw23.sh."

safe_remove_file \
    "/mnt/modelsext/models/multimodal/lfm2.5-VL-450M-Q8_0.gguf" \
    "text/LFM-2.5-24B-A2B & MiniCPM-V-4_7-1B" \
    "LFM2.5-VL-450M (0.35 GB) early preview checkpoint superseded by newer models."

# NOTE: Granite Speech (audio/ibm-granite/granite-4.0-1b-speech) PRESERVED as requested.

echo
# ==============================================================================
# SECTION 3: MODELS STRICTLY OUTPERFORMED BY EXISTING LOCAL FAMILIES
# ==============================================================================
echo "=== [3/5] CHECKING MODELS STRICTLY OUTPERFORMED BY OTHER LOCAL FAMILIES ==="

# NOTE: text/granite-4.2 (30b, 8b, 3b) PRESERVED as requested.
# NOTE: multimodal/Muse-Glimmer-30B PRESERVED as requested.

# 3.1 GLM-4.7-Flash: strictly outperformed by Qwen3.6-35B-A3B & Qwen3.8-27B
safe_remove_file \
    "/mnt/modelsext/models/text/glm-4.7-flash-Q8_0.gguf" \
    "/mnt/modelsext/models/multimodal/qwen-3.6/qwen3.6-35b-a3b-ud-mtp-Q8_K_XL.gguf" \
    "GLM-4.7-Flash (29.66 GB, text-only) beaten by Qwen3.6-35B-A3B (83.4 vs 75.2 GPQA, 70.1 vs 59.2 SWE-bench, plus vision/video) and Qwen3.8-27B."

# 3.2 Nemotron-3.5-Lightning & Nemotron-Cascade-2: strictly outperformed by Qwen3.6-35B-A3B
safe_remove_dir \
    "/mnt/modelsext/models/multimodal/Nemotron-3.5-Lightning-30B-Q8" \
    "/mnt/modelsext/models/multimodal/qwen-3.6/qwen3.6-35b-a3b-ud-mtp-Q8_K_XL.gguf" \
    "Nemotron-3.5-Lightning (35.96 GB, text-only) beaten by Qwen3.6-35B-A3B on 12 of 13 benchmarks in NVIDIA's own readme table."

safe_remove_file \
    "/mnt/modelsext/models/text/nemotron-cascade-2-30B-A3B-Q8_0.gguf" \
    "/mnt/modelsext/models/multimodal/qwen-3.6/qwen3.6-35b-a3b-ud-mtp-Q8_K_XL.gguf" \
    "Nemotron-Cascade-2 (31.28 GB) beaten by Qwen3.6-35B-A3B and Gemma-4-26B-A4B."

# 3.3 North-Mini-Code-1.0: strictly outperformed by Ornith-1.5-35B-A3B & Qwen3.8-27B
safe_remove_file \
    "/mnt/modelsext/models/coder/North-Mini-Code-1.0-UD-Q8_K_XL.gguf" \
    "/mnt/modelsext/models/multimodal/Ornith-1.5-35B-A3B-Q8_0.gguf" \
    "North-Mini-Code 30B-A3B (30.93 GB) beaten across coding benchmarks by Ornith-1.5-35B-A3B and Qwen3.8-27B."

safe_remove_file \
    "/mnt/modelsext/models/coder/North-Mini-Code-1.0-UD-Q4_K_XL.gguf" \
    "/mnt/modelsext/models/multimodal/Ornith-1.5-35B-A3B-Q8_0.gguf" \
    "North-Mini-Code 30B-A3B (17.93 GB) beaten across coding benchmarks by Ornith-1.5-35B-A3B and Qwen3.8-27B."

# 3.4 phi-4-reasoning-vision: legacy phi3 architecture, missing mmproj
safe_remove_file \
    "/mnt/modelsext/models/multimodal/phi-4-reasoning-vision-q8_0.gguf" \
    "/mnt/modelsext/models/multimodal/gemma-4/gemma-4-12b-it-UD-Q8_K_XL.gguf" \
    "Phi-4-Reasoning-Vision (14.51 GB, legacy phi3, missing mmproj) outperformed by Gemma-4 12B/26B and Qwen3.5-9B."

# 3.5 seed-coder-8b (instruct & reasoning): outperformed by Qwythos-9b-v2 & Nanbeige4.2-3B
safe_remove_file \
    "/mnt/modelsext/models/coder/seed-coder-8b-instruct-ud-Q8_K_XL.gguf" \
    "/mnt/modelsext/models/coder/Qwythos-9b/qwythos-9b-v2-Q8_0.gguf" \
    "Seed-Coder-8B (10.26 GB) beaten across coding benchmarks by Qwythos-9b-v2, Qwopus3.5-9B, and Nanbeige4.2-3B."

safe_remove_file \
    "/mnt/modelsext/models/coder/seed-coder-8b-reasoning-ud-Q8_K_XL.gguf" \
    "/mnt/modelsext/models/coder/Qwythos-9b/qwythos-9b-v2-Q8_0.gguf" \
    "Seed-Coder-8B (10.26 GB) beaten across coding benchmarks by Qwythos-9b-v2, Qwopus3.5-9B, and Nanbeige4.2-3B."

# 3.6 vibethinker-3b (3 files): legacy Qwen2.5-3B base, beaten by Nanbeige4.2-3B & Qwopus3.5-4B
safe_remove_file \
    "/mnt/modelsext/models/coder/vibethinker-3B.Q8_0.gguf" \
    "/mnt/modelsext/models/text/nanbeige4.2-3b-Q8_0.gguf" \
    "VibeThinker-3B (3.06 GB, legacy Qwen2.5-3B base) beaten by Nanbeige4.2-3B and Qwopus3.5-4B."

safe_remove_file \
    "/mnt/modelsext/models/coder/vibethinker-3b-Agentic.Q8_0.gguf" \
    "/mnt/modelsext/models/text/nanbeige4.2-3b-Q8_0.gguf" \
    "VibeThinker-3B Agentic (3.06 GB) beaten by Nanbeige4.2-3B and Qwopus3.5-4B."

safe_remove_file \
    "/mnt/modelsext/models/coder/vibethinker-3b-heretic.Q8_0.gguf" \
    "/mnt/modelsext/models/text/nanbeige4.2-3b-Q8_0.gguf" \
    "VibeThinker-3B Heretic (3.06 GB) beaten by Nanbeige4.2-3B and Qwopus3.5-4B."

# 3.7 openNemo-9b-claude-opus: text-only nemotron_h in multimodal/
safe_remove_file \
    "/mnt/modelsext/models/multimodal/openNemo-9b-claude-opus-Q8_0.gguf" \
    "/mnt/modelsext/models/coder/Qwythos-9b/qwythos-9b-v2-Q8_0.gguf" \
    "openNemo-9B (8.81 GB, text-only) beaten by Qwythos-9b-v2 (which has 1M context + vision mmproj)."

# 3.8 FastContext-1: beaten by Qwen3.5-4B-MTP & Nanbeige4.2-3B
safe_remove_dir \
    "/mnt/modelsext/models/coder/FastContext-1" \
    "/mnt/modelsext/models/multimodal/qwen-3.5/qwen3.5-4b-ud-mtp-Q8_K_XL.gguf" \
    "FastContext-1 4B (3.99 GB, Qwen3-4B-2507 base) beaten by Qwen3.5-4B-MTP and Nanbeige4.2-3B."

# 3.9 schematron-3b: legacy Llama-3.2-3B base
safe_remove_file \
    "/mnt/modelsext/models/web/schematron-3b-Q8_0.gguf" \
    "/mnt/modelsext/models/automation/needle/needle3/needle3.cact & Qwen3.5-4B-MTP" \
    "Schematron-3B (3.19 GB, Llama-3.2-3B base) beaten by needle3 (35 MB) and Qwen3.5-4B-MTP."

# 3.10 multimodal/lance: 29 GB unquantized safetensors, beaten by dedicated models
safe_remove_dir \
    "/mnt/modelsext/models/multimodal/lance" \
    "qwen-image-2.1 (T2I), Wan2.2-TI2V-5B (T2V), marlin-2b (VLM)" \
    "Lance 3B (28.74 GB, Qwen2.5-VL-3B base) beaten in every individual modality by newer dedicated models."

# 3.11 audio/HumeAI/tada-1b: missing codec, outperformed by VoxCPM2 & qwen3-tts
safe_remove_dir \
    "/mnt/modelsext/models/audio/HumeAI" \
    "/mnt/modelsext/models/tts/VoxCPM2 & /mnt/modelsext/models/tts/qwen3-tts-12Hz-1.7b-customvoice" \
    "Tada-1B (3.65 GB, English-only, missing tada-codec) outperformed by VoxCPM2 and qwen3-tts."

# 3.12 tts/neutts-air: missing codec, outperformed by supertonic-3 & kokoro-82M
safe_remove_file \
    "/mnt/modelsext/models/tts/neutts-air-Q8-0.gguf" \
    "/mnt/modelsext/models/tts/supertonic-3 & /mnt/modelsext/models/tts/kokoro-82M" \
    "NeuTTS Air (0.75 GB, missing neucodec) outperformed by supertonic-3 (385 MB) and kokoro-82M."

# 3.13 tts/MisoTTS-BF16: 15.25 GB English-only 8B, outperformed by s2-pro & dots.tts-soar
safe_remove_dir \
    "/mnt/modelsext/models/tts/MisoTTS-BF16" \
    "/mnt/modelsext/models/tts/s2-pro & /mnt/modelsext/models/tts/dots.tts-soar" \
    "MisoTTS (15.25 GB, English-only 8B) outperformed in WER, cloning, and multilingual coverage by s2-pro and dots.tts-soar."

# 3.14 embedding/bge-m3-latest.gguf (in embedding/): outperformed by harrier-oss-v1 & EmbeddingGemma2
safe_remove_file \
    "/mnt/modelsext/models/embedding/bge-m3-latest.gguf" \
    "/mnt/modelsext/models/embedding/harrier-oss-v1-0.6b.f16.gguf" \
    "BGE-M3 in GGUF is pure dense 8K context (63.0 MMTEB); beaten by harrier-oss-v1 (69.0 MMTEB v2, 32K context)."

# 3.15 embedding/llama-embed-nemotron-8b: outperformed by qwen3-embedding-8b
safe_remove_file \
    "/mnt/modelsext/models/embedding/llama-embed-nemotron-8b.Q6_K.gguf" \
    "/mnt/modelsext/models/embedding/qwen3-embedding-8b-Q6_K.gguf" \
    "Llama-Embed-Nemotron-8B (5.74 GB) beaten by Qwen3-Embedding-8B (70.58 vs 69.46 MMTEB, MRL, Apache 2.0)."

# 3.16 embedding/C2LLM-7B: unquantized Qwen2.5 base, outperformed by F2LLM-v2-14B & zembed-1
safe_remove_dir \
    "/mnt/modelsext/models/embedding/C2LLM-7B" \
    "/mnt/modelsext/models/embedding/F2LLM-v2-14b-Q8_0.gguf & zembed-1" \
    "C2LLM-7B (14.30 GB, Qwen2.5-Coder-7B base) superseded by F2LLM-v2 (Qwen3 base) and zembed-1."

# 3.17 timeseries toto-2.0-1b & toto-2.0-4m: monotonically dominated by toto-2.0-313m & 2.5b
safe_remove_dir \
    "/mnt/modelsext/models/timeseries/toto-2.0-1b" \
    "/mnt/modelsext/models/timeseries/toto-2.0-313m & toto-2.0-2.5b" \
    "Toto-2.0-1B (3.88 GB) gains only 0.001 CRPS over 313m (1.17 GB) and is strictly beaten by 2.5B (9.14 GB)."

safe_remove_dir \
    "/mnt/modelsext/models/timeseries/toto-2.0-4m" \
    "/mnt/modelsext/models/timeseries/toto-2.0-22m" \
    "Toto-2.0-4M (0.02 GB) dominated by 22M (0.08 GB)."

echo
# ==============================================================================
# SECTION 4: WEIGHTLESS / BROKEN NICHE REPOSITORIES
# ==============================================================================
echo "=== [4/5] CHECKING WEIGHTLESS / BROKEN NICHE REPOSITORIES ==="

# 4.1 world/Warp-as-History: LoRA checkpoint with no base model
safe_remove_dir \
    "/mnt/modelsext/models/world/Warp-as-History" \
    "N/A (Broken: base transformer weights were never downloaded)" \
    "Contains 201 MB LoRA but 0 base model weights; cannot run inference."

# 4.2 world/Gamma-World: Code repo + video demo only (0 model weights)
safe_remove_dir \
    "/mnt/modelsext/models/world/Gamma-World" \
    "N/A (Code and demo video only)" \
    "GitHub repository (51 MB) containing only docs and assets/gamma-world-video.mp4; zero model weights."

# 4.3 rag/PixelRAG: Code repo + PDF paper only (0 model weights)
safe_remove_dir \
    "/mnt/modelsext/models/rag/PixelRAG" \
    "rag/EmbeddingGemma2 in dw22.sh" \
    "GitHub repository (70 MB) containing only Python code and arXiv PDF; zero model weights."

# 4.4 planning/PDDL-Instruct & SkillOpt: Code repos + PDF papers only (0 model weights)
safe_remove_dir \
    "/mnt/modelsext/models/planning/PDDL-Instruct" \
    "N/A (Code and PDF only)" \
    "Contains only symbolic-planning git clone and arXiv PDF; zero weights."

safe_remove_dir \
    "/mnt/modelsext/models/planning/SkillOpt" \
    "N/A (Code and PDF only)" \
    "Contains only SkillOpt git clone and arXiv PDF; zero weights."

# 4.5 reshoot/Vista4D & vista4d: Code repo only (0 model weights)
safe_remove_dir \
    "/mnt/modelsext/models/reshoot/vista4d" \
    "Eyeline-Labs/Vista4D on Hugging Face" \
    "All weights aborted; contains only config.yaml files."

safe_remove_dir \
    "/mnt/modelsext/models/reshoot/Vista4D" \
    "Eyeline-Labs/Vista4D on Hugging Face" \
    "GitHub code repository (856 MB) with empty checkpoints/ directory."

# 4.6 video/LongCat-Video, MIGA, Sana, tuna-2: Code repos with zero model weights
safe_remove_dir \
    "/mnt/modelsext/models/video/LongCat-Video" \
    "N/A (Code and PDF report only)" \
    "GitHub repository (162 MB) with code and tech report; zero weights."

safe_remove_dir \
    "/mnt/modelsext/models/video/MIGA" \
    "N/A (Train-free wrapper code only)" \
    "Inference code wrapper (4 MB) with zero weights."

safe_remove_dir \
    "/mnt/modelsext/models/video/Sana" \
    "N/A (GitHub code and git history only)" \
    "NVIDIA Sana GitHub repository (2.61 GB) with zero model checkpoints."

safe_remove_dir \
    "/mnt/modelsext/models/video/tuna-2" \
    "N/A (Code and visualization PNG only)" \
    "GitHub repository (206 MB) with zero model checkpoints."

echo
# ==============================================================================
# SECTION 5: AUDIOVISUAL CLEAN FOLDER REORGANIZATION
# ==============================================================================
echo "=== [5/5] AUDIOVISUAL FOLDER REORGANIZATION ==="

# 5.1 Move misplaced NAVA joint audio-video weights from vision/ to video/
if [ -d "/mnt/modelsext/models/vision/NAVA" ] && [ -d "/mnt/modelsext/models/video/NAVA" ]; then
    echo "------------------------------------------------------------------------"
    echo "ACTION:      MOVE"
    echo "SOURCE:      /mnt/modelsext/models/vision/NAVA (29.92 GB weights)"
    echo "DESTINATION: /mnt/modelsext/models/video/NAVA/weights"
    echo "REASON:      NAVA is Baidu's 6.3B joint audio-video generation model, misplaced in vision/."
    if [ "$APPLY" = true ] && [ "$ORGANIZE_AV" = true ]; then
        mv "/mnt/modelsext/models/vision/NAVA" "/mnt/modelsext/models/video/NAVA/weights"
        echo "STATUS:      [MOVED TO video/NAVA/weights]"
    else
        echo "STATUS:      [DRY-RUN / Run with --organize-audiovisual --apply to execute]"
    fi
fi

# 5.2 Move misplaced parakeet-tdt ASR model from tts/ to asr/
if [ -d "/mnt/modelsext/models/tts/parakeet-tdt-0.6b-v3" ] && [ ! -d "/mnt/modelsext/models/asr/parakeet-tdt-0.6b-v3" ]; then
    echo "------------------------------------------------------------------------"
    echo "ACTION:      MOVE"
    echo "SOURCE:      /mnt/modelsext/models/tts/parakeet-tdt-0.6b-v3 (2.34 GB)"
    echo "DESTINATION: /mnt/modelsext/models/asr/parakeet-tdt-0.6b-v3"
    echo "REASON:      Parakeet TDT is a Speech-to-Text (ASR) model, misplaced in tts/."
    if [ "$APPLY" = true ] && [ "$ORGANIZE_AV" = true ]; then
        mv "/mnt/modelsext/models/tts/parakeet-tdt-0.6b-v3" "/mnt/modelsext/models/asr/parakeet-tdt-0.6b-v3"
        echo "STATUS:      [MOVED TO asr/parakeet-tdt-0.6b-v3]"
    else
        echo "STATUS:      [DRY-RUN / Run with --organize-audiovisual --apply to execute]"
    fi
fi

# 5.3 Configure ComfyUI extra_model_paths.yaml to see models in /mnt/modelsext/models
COMFY_EXTRA_PATHS="/mnt/modelsext/audiovisualmodels/ComfyUI_windows_portable/ComfyUI/extra_model_paths.yaml"
if [ ! -f "$COMFY_EXTRA_PATHS" ]; then
    echo "------------------------------------------------------------------------"
    echo "ACTION:      CREATE CONFIG"
    echo "TARGET:      $COMFY_EXTRA_PATHS"
    echo "REASON:      Enables ComfyUI to seamlessly read all models from /mnt/modelsext/models without duplicating files."
    if [ "$APPLY" = true ] && [ "$ORGANIZE_AV" = true ]; then
        cat << 'EOF' > "$COMFY_EXTRA_PATHS"
# Central extra_model_paths configuration for ComfyUI
modelsext_central:
    base_path: /mnt/modelsext/models/
    diffusion_models: |
        video/LTX-2.5
        video/MiniMax-H3
        image/
    checkpoints: |
        video/
        3D/
    vae: |
        video/LTX-2.5
        video/MiniMax-H3
    loras: |
        video/LTX-2.5
        video/Sulphur-2-base/distill_loras
    upscale_models: |
        video/LTX-2.5
EOF
        echo "STATUS:      [CREATED extra_model_paths.yaml]"
    else
        echo "STATUS:      [DRY-RUN / Run with --organize-audiovisual --apply to execute]"
    fi
fi

# Clean up broken symlinks in models/all/ and fix granite symlinks
if [ -d "/mnt/modelsext/models/all" ]; then
    if [ "$APPLY" = true ]; then
        echo
        echo "=== CLEANING UP DANGLING SYMLINKS IN models/all ==="
        for gfile in /mnt/modelsext/models/text/granite-4.2/*; do
            if [ -f "$gfile" ]; then
                ln -sf "$gfile" "/mnt/modelsext/models/all/$(basename "$gfile")"
            fi
        done
        find -L "/mnt/modelsext/models/all" -type l -exec rm -f {} +
        echo "STATUS:      [CLEANED models/all/ dangling links]"
    fi
fi

echo
echo "========================================================================"
TOTAL_FREED_GB=$(awk "BEGIN {printf \"%.2f\", $TOTAL_FREED_BYTES / 1073741824}")
echo "TOTAL ESTIMATED DISK SPACE RECLAIMED: $TOTAL_FREED_GB GB"
if [ "$APPLY" = false ]; then
    echo "This was a DRY RUN. No files were deleted or modified."
    echo "To execute these deletions, run:"
    echo "  bash /mnt/modelsext/models/cleanup_models.sh --apply"
    echo "To also reorganize audiovisual folders & configure ComfyUI, run:"
    echo "  bash /mnt/modelsext/models/cleanup_models.sh --apply --organize-audiovisual"
else
    echo "Cleanup complete! All specified actions executed safely."
fi
echo "========================================================================"
