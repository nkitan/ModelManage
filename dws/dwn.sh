#!/bin/bash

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
cd $MODELS_ROOT

hf download AtomicChat/Ling-3.0-flash-GGUF --include "AD-IQ3_M/*" --local-dir ./coder/Ling-3.0-Flash/ling-3.0-flash-gguf
aria2c -c -x 16 -s 16 -o ./multimodal/qwen-3.6/qwen3.6-27b-fable-fusion-711-uncensored-heretic-nm-dau-neo-max-mtp.gguf https://huggingface.co/DavidAU/Qwen3.6-27B-Fable-Fusion-711-Uncensored-Heretic-NM-DAU-NEO-MAX-MTP-GGUF/resolve/main/Qwen3.6-27B-Fable-Fus-711-UnHeretic-NM-DAU-NEO-MAX-NEO-MTP-Q8_0.gguf
hf download Abiray/MiniMax-H3-GGUF \
  unet/MiniMax-H3-FL2VA-Q8_0.gguf \
  --local-dir ./video/MiniMax-H3/diffusion_models/
hf download Abiray/MiniMax-H3-GGUF \
  clip/qwen3vl_32b_minimax_h3-Q8_0.gguf \
  --local-dir ./video/MiniMax-H3/text_encoders/
hf download Comfy-Org/MiniMax-H3 \
  vae/minimax_h3_video_vae_fp16.safetensors \
  vae/minimax_h3_audio_vae_fp32.safetensors \
  --local-dir ./video/MiniMax-H3/
# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
