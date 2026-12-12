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

#aria2c -c -x 16 -s 16 -o ./qat/google/gemma-4-31b_q4_0-it.gguf https://huggingface.co/google/gemma-4-31B-it-qat-q4_0-gguf/resolve/main/gemma-4-31B_q4_0-it.gguf
#aria2c -c -x 16 -s 16 -o ./qat/google/gemma-4-26b-it-mmproj.gguf https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/main/gemma-4-26B-it-mmproj.gguf
#aria2c -c -x 16 -s 16 -o ./qat/google/gemma-4-e2b_q4_0-it.gguf https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/resolve/main/gemma-4-E2B_q4_0-it.gguf
#aria2c -c -x 16 -s 16 -o ./qat/google/gemma-4-e4b_q4_0-it.gguf https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-E4B_q4_0-it.gguf
aria2c -c -x 16 -s 16 -o ./diffusion/diffusiongemma-26b-a4b-it-Q8_0.gguf https://huggingface.co/unsloth/diffusiongemma-26B-A4B-it-GGUF/resolve/main/diffusiongemma-26B-A4B-it-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./diffusion/diffusiongemma-26b-a4b-it-Q4_K_M.gguf https://huggingface.co/unsloth/diffusiongemma-26B-A4B-it-GGUF/resolve/main/diffusiongemma-26B-A4B-it-Q4_K_M.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
