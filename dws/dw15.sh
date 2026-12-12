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

hf download ATH-MaaS/OvisOCR2 --local-dir ./ocr/ovisocr2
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

aria2c -c -x 16 -s 16 -o ./coder/deepseek-v4-flash-0731/deepseek-v4-flash-0731-ud-Q4_K_XL-00001-of-00005.gguf https://huggingface.co/unsloth/DeepSeek-V4-Flash-0731-GGUF/resolve/main/UD-Q4_K_XL/DeepSeek-V4-Flash-0731-UD-Q4_K_XL-00001-of-00005.gguf
aria2c -c -x 16 -s 16 -o ./coder/deepseek-v4-flash-0731/deepseek-v4-flash-0731-ud-Q4_K_XL-00002-of-00005.gguf https://huggingface.co/unsloth/DeepSeek-V4-Flash-0731-GGUF/resolve/main/UD-Q4_K_XL/DeepSeek-V4-Flash-0731-UD-Q4_K_XL-00002-of-00005.gguf
aria2c -c -x 16 -s 16 -o ./coder/deepseek-v4-flash-0731/deepseek-v4-flash-0731-ud-Q4_K_XL-00003-of-00005.gguf https://huggingface.co/unsloth/DeepSeek-V4-Flash-0731-GGUF/resolve/main/UD-Q4_K_XL/DeepSeek-V4-Flash-0731-UD-Q4_K_XL-00003-of-00005.gguf
aria2c -c -x 16 -s 16 -o ./coder/deepseek-v4-flash-0731/deepseek-v4-flash-0731-ud-Q4_K_XL-00004-of-00005.gguf https://huggingface.co/unsloth/DeepSeek-V4-Flash-0731-GGUF/resolve/main/UD-Q4_K_XL/DeepSeek-V4-Flash-0731-UD-Q4_K_XL-00004-of-00005.gguf
aria2c -c -x 16 -s 16 -o ./coder/deepseek-v4-flash-0731/deepseek-v4-flash-0731-ud-Q4_K_XL-00005-of-00005.gguf https://huggingface.co/unsloth/DeepSeek-V4-Flash-0731-GGUF/resolve/main/UD-Q4_K_XL/DeepSeek-V4-Flash-0731-UD-Q4_K_XL-00005-of-00005.gguf

aria2c -c -x 16 -s 16 -o ./coder/laguna-s-2.1-UD-Q4_K_XL/laguna-s-2.1-UD-Q4_K_XL-00001-of-00003 https://huggingface.co/unsloth/Laguna-S-2.1-GGUF/resolve/main/UD-Q4_K_XL/Laguna-S-2.1-UD-Q4_K_XL-00001-of-00003.gguf
aria2c -c -x 16 -s 16 -o ./coder/laguna-s-2.1-UD-Q4_K_XL/laguna-s-2.1-UD-Q4_K_XL-00002-of-00003 https://huggingface.co/unsloth/Laguna-S-2.1-GGUF/resolve/main/UD-Q4_K_XL/Laguna-S-2.1-UD-Q4_K_XL-00002-of-00003.gguf
aria2c -c -x 16 -s 16 -o ./coder/laguna-s-2.1-UD-Q4_K_XL/laguna-s-2.1-UD-Q4_K_XL-00003-of-00003 https://huggingface.co/unsloth/Laguna-S-2.1-GGUF/resolve/main/UD-Q4_K_XL/Laguna-S-2.1-UD-Q4_K_XL-00003-of-00003.gguf
# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
