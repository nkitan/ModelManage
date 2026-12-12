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

aria2c -c -x 16 -s 16 -o ./text/mellum2-12b-a2.5b-thinking-Q8_0.gguf https://huggingface.co/JetBrains/Mellum2-12B-A2.5B-Thinking-GGUF-Q8_0/resolve/main/Mellum2-12B-A2.5B-Thinking-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/mellum2-12b-a2.5b-instruct-Q8_0.gguf https://huggingface.co/JetBrains/Mellum2-12B-A2.5B-Instruct-GGUF-Q8_0/resolve/main/Mellum2-12B-A2.5B-Instruct-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./text/mellum2-12b-a2.5b-thinking-Q4_K_M.gguf https://huggingface.co/JetBrains/Mellum2-12B-A2.5B-Thinking-GGUF-Q4_K_M/resolve/main/Mellum2-12B-A2.5B-Thinking-Q4_K_M.gguf
aria2c -c -x 16 -s 16 -o ./text/mellum2-12b-a2.5b-instruct-Q4_K_M.gguf https://huggingface.co/JetBrains/Mellum2-12B-A2.5B-Instruct-GGUF-Q4_K_M/resolve/main/Mellum2-12B-A2.5B-Instruct-Q4_K_M.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
