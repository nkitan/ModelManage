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

aria2c -c -x 16 -s 16 -o ./coder/Qwythos-9b/qwythos-9b-v2-Q8_0.gguf https://huggingface.co/empero-ai/Qwythos-9B-v2-GGUF/resolve/main/Qwythos-9B-v2-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./coder/Qwythos-9b/qwythos-9b-v2-Q6_K.gguf https://huggingface.co/empero-ai/Qwythos-9B-v2-GGUF/resolve/main/Qwythos-9B-v2-Q6_K.gguf
aria2c -c -x 16 -s 16 -o ./coder/Qwythos-9b/qwythos-9b-v2-mmproj-Qwythos-9B-v2-BF16.gguf https://huggingface.co/empero-ai/Qwythos-9B-v2-GGUF/resolve/main/mmproj-Qwythos-9B-v2-BF16.gguf
aria2c -c -x 16 -s 16 -o ./text/Bonsai-27b/bonsai-27b-dspark-bf16.gguf https://huggingface.co/prism-ml/Bonsai-27B-gguf/resolve/main/Bonsai-27B-dspark-bf16.gguf
aria2c -c -x 16 -s 16 -o ./text/Bonsai-27b/bonsai-27b-mmproj-BF16.gguf https://huggingface.co/prism-ml/Bonsai-27B-gguf/resolve/main/Bonsai-27B-mmproj-BF16.gguf
aria2c -c -x 16 -s 16 -o ./text/Bonsai-27b/ternary-bonsai-27b-dspark-bf16.gguf https://huggingface.co/prism-ml/Ternary-Bonsai-27B-gguf/resolve/main/Ternary-Bonsai-27B-dspark-bf16.gguf
aria2c -c -x 16 -s 16 -o ./text/Bonsai-27b/ternary-bonsai-27b-mmproj-BF16.gguf https://huggingface.co/prism-ml/Ternary-Bonsai-27B-gguf/resolve/main/Ternary-Bonsai-27B-mmproj-BF16.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
