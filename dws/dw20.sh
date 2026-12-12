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

aria2c -c -x 16 -s 16 -o ./multimodal/qwen-3.8/qwen3.8-27b-ud-Q8_K_XL.gguf https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/resolve/main/Qwen3.8-27B-UD-Q8_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-8b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-8b-GGUF/resolve/main/granite-4.2-8b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-3b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-3b-GGUF/resolve/main/granite-4.2-3b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/granite-4.2/granite-4.2-30b-Q8_0.gguf https://huggingface.co/ibm-granite/granite-4.2-30b-GGUF/resolve/main/granite-4.2-30b-Q8_0.gguf
# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
