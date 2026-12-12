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

aria2c -c -x 16 -s 16 -o ./qat/gemma-4-31b-it-qat-ud-Q4_K_XL.gguf https://huggingface.co/unsloth/gemma-4-31B-it-qat-GGUF/resolve/main/gemma-4-31B-it-qat-UD-Q4_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-31b-it-qat-mmproj-F16.gguf https://huggingface.co/unsloth/gemma-4-31B-it-qat-GGUF/resolve/main/mmproj-F16.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-26b-a4b-it-qat-ud-Q4_K_XL.gguf https://huggingface.co/unsloth/gemma-4-26B-A4B-it-qat-GGUF/resolve/main/gemma-4-26B-A4B-it-qat-UD-Q4_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-26b-a4b-it-qat-mmproj-F16.gguf https://huggingface.co/unsloth/gemma-4-26B-A4B-it-qat-GGUF/resolve/main/mmproj-F16.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-12b-it-qat-ud-Q4_K_XL.gguf https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF/resolve/main/gemma-4-12B-it-qat-UD-Q4_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-12b-it-qat-mmproj-F16.gguf https://huggingface.co/unsloth/gemma-4-12B-it-qat-GGUF/resolve/main/mmproj-F16.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e4b-it-qat-ud-Q4_K_XL.gguf https://huggingface.co/unsloth/gemma-4-E4B-it-qat-GGUF/resolve/main/gemma-4-E4B-it-qat-UD-Q4_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e4b-it-qat-mmproj-F16.gguf https://huggingface.co/unsloth/gemma-4-E4B-it-qat-GGUF/resolve/main/mmproj-F16.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e2b-it-qat-ud-Q4_K_XL.gguf https://huggingface.co/unsloth/gemma-4-E2B-it-qat-GGUF/resolve/main/gemma-4-E2B-it-qat-UD-Q4_K_XL.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e2b-it-qat-mmproj-F16.gguf https://huggingface.co/unsloth/gemma-4-E2B-it-qat-GGUF/resolve/main/mmproj-F16.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
