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

hf download fishaudio/s2-pro --local-dir ./tts/s2-pro
aria2c -c -x 16 -s 16 -o ./tts/inflect_micro_v2_f16.gguf https://huggingface.co/remixerdec/Inflect-Micro-v2-GGUF/resolve/main/inflect_micro_v2_f16.gguf
hf download unsloth/DeepSeek-V4-Flash-0731-GGUF --include "UD-Q4_K_XL/*" --local-dir ./coder/deepseek-v4-flash-0731-gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
