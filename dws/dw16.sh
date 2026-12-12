#!/usr/bin/env bash
set -euo pipefail

# ==========================================
# TMUX ENFORCEMENT
# ==========================================
if [ -z "$TMUX" ]; then
    echo "Not running in tmux. Starting a background tmux session named 'hf_downloads'..."
    SCRIPT_PATH=$(realpath "$0")
    tmux new-session -d -s hf_downloads "bash \"$SCRIPT_PATH\""
    echo "Downloads have started in the background!"
    echo "To view progress, run: tmux attach -t hf_downloads"
    exit 0
fi

# ==========================================
# DOWNLOAD COMMANDS
# ==========================================
MODELS_ROOT=/mnt/modelsext/models
COMFY_ROOT=/mnt/modelsext/audiovisualmodels/ComfyUI_windows_portable/ComfyUI
cd "$MODELS_ROOT"

download() {
    local url=$1
    local destination=$2
    mkdir -p "$(dirname "$destination")"
    aria2c -c -x 16 -s 16 --file-allocation=none -d "$(dirname "$destination")" \
      -o "$(basename "$destination")" "$url"
}

# Existing downloads, now resumable aria2c downloads.
download "https://huggingface.co/AtomicChat/Ling-3.0-flash-GGUF/resolve/main/AD-IQ3_M/Ling-3.0-flash-AD-IQ3_M-00001-of-00002.gguf" \
  "$MODELS_ROOT/coder/Ling-3.0-Flash/ling-3.0-flash-gguf/AD-IQ3_M/Ling-3.0-flash-AD-IQ3_M-00001-of-00002.gguf"
download "https://huggingface.co/AtomicChat/Ling-3.0-flash-GGUF/resolve/main/AD-IQ3_M/Ling-3.0-flash-AD-IQ3_M-00002-of-00002.gguf" \
  "$MODELS_ROOT/coder/Ling-3.0-Flash/ling-3.0-flash-gguf/AD-IQ3_M/Ling-3.0-flash-AD-IQ3_M-00002-of-00002.gguf"
download "https://huggingface.co/DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF/resolve/main/Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q8_0.gguf" \
  "$MODELS_ROOT/multimodal/qwen-3.6/qwen3.6-27b-fable-fusion-711-uncensored-heretic-nm-dau-neo-max-mtp.gguf"

# Native H3 FL2VA: the quality-first ComfyUI path.
download "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors" \
  "$COMFY_ROOT/models/diffusion_models/minimax_h3_fl2va_pruned_bf16.safetensors"
download "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors" \
  "$COMFY_ROOT/models/text_encoders/qwen3vl_32b_minimax_h3_bf16.safetensors"
download "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors" \
  "$MODELS_ROOT/video/MiniMax-H3/vae/minimax_h3_video_vae_fp16.safetensors"
download "https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors" \
  "$MODELS_ROOT/video/MiniMax-H3/vae/minimax_h3_audio_vae_fp32.safetensors"
mkdir -p "$COMFY_ROOT/models/vae"
ln -sfn "$MODELS_ROOT/video/MiniMax-H3/vae/minimax_h3_video_vae_fp16.safetensors" "$COMFY_ROOT/models/vae/minimax_h3_video_vae_fp16.safetensors"
ln -sfn "$MODELS_ROOT/video/MiniMax-H3/vae/minimax_h3_audio_vae_fp32.safetensors" "$COMFY_ROOT/models/vae/minimax_h3_audio_vae_fp32.safetensors"

# Fast preview branch; do not use this LoRA for the final quality pass.
download "https://huggingface.co/Kijai/MiniMax-H3_comfy/resolve/main/loras/minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors" \
  "$COMFY_ROOT/models/loras/minimax_h3_fl2v_lightx2v_turbo_4step_v0.1_comfy.safetensors"

# Runnable GGUF fallback workflows and matching weights.
download "https://huggingface.co/Abiray/MiniMax-H3-GGUF/resolve/main/unet/MiniMax-H3-FL2VA-Q8_0.gguf" \
  "$COMFY_ROOT/models/unet/MiniMax-H3-FL2VA-Q8_0.gguf"
download "https://huggingface.co/Abiray/MiniMax-H3-GGUF/resolve/main/text_encoders/qwen3vl_32b_minimax_h3-Q4_K_M.gguf" \
  "$COMFY_ROOT/models/text_encoders/qwen3vl_32b_minimax_h3-Q4_K_M.gguf"
download "https://huggingface.co/Abiray/MiniMax-H3-GGUF/resolve/main/minimax_fl2v_gguf_workflow.json" \
  "$COMFY_ROOT/user/default/workflows/minimax_fl2v_gguf_workflow.json"
download "https://huggingface.co/Abiray/MiniMax-H3-GGUF/resolve/main/minimax_ref2va_gguf_workflow.json" \
  "$COMFY_ROOT/user/default/workflows/minimax_ref2va_gguf_workflow.json"
# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
