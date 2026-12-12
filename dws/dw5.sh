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

aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-27b-v2-mtp-Q8_0.gguf https://huggingface.co/Jackrong/Qwopus3.6-27B-v2-MTP-GGUF/resolve/main/Qwopus3.6-27B-v2-MTP-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-27b-v2-mtp-Q4_K_M.gguf https://huggingface.co/Jackrong/Qwopus3.6-27B-v2-MTP-GGUF/resolve/main/Qwopus3.6-27B-v2-MTP-Q4_K_M.gguf
aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-27b-v2-mtp-mmproj-F32.gguf https://huggingface.co/Jackrong/Qwopus3.6-27B-v2-MTP-GGUF/resolve/main/mmproj-F32.gguf
aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-35b-a3b-v1-mtp-Q4_K_M.gguf https://huggingface.co/Jackrong/Qwopus3.6-35B-A3B-v1-MTP-GGUF/resolve/main/Qwopus3.6-35B-A3B-v1-MTP-Q4_K_M.gguf
aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-35b-a3b-v1-mtp-Q8_0.gguf https://huggingface.co/Jackrong/Qwopus3.6-35B-A3B-v1-MTP-GGUF/resolve/main/Qwopus3.6-35B-A3B-v1-MTP-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./mtp/qwopus3.6-35b-a3b-v1-mtp-mmproj-F32.gguf https://huggingface.co/Jackrong/Qwopus3.6-35B-A3B-v1-MTP-GGUF/resolve/main/mmproj-F32.gguf
aria2c -c -x 16 -s 16 -o ./coder/qwopus3.5-9b-coder-mtp-Q8_0.gguf https://huggingface.co/Jackrong/Qwopus3.5-9B-Coder-MTP-GGUF/resolve/main/Qwopus3.5-9B-Coder-MTP-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./coder/qwopus3.5-9b-coder-mtp-Q6_K.gguf https://huggingface.co/Jackrong/Qwopus3.5-9B-Coder-MTP-GGUF/resolve/main/Qwopus3.5-9B-Coder-MTP-Q6_K.gguf
aria2c -c -x 16 -s 16 -o ./coder/qwopus3.5-9b-coder-mtp-mmproj-F32.gguf https://huggingface.co/Jackrong/Qwopus3.5-9B-Coder-MTP-GGUF/resolve/main/mmproj-F32.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-12b-it-qat-q4_0.gguf https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf/resolve/main/gemma-4-12b-it-qat-q4_0.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-12b-it-qat-q4_0-mmproj-gemma-4-12b-it-qat-q4_0.gguf https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf/resolve/main/mmproj-gemma-4-12b-it-qat-q4_0.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e4b_q4_0-it.gguf https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-E4B_q4_0-it.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e4b-it-mmproj.gguf https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-E4B-it-mmproj.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e2b_q4_0-it.gguf https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/resolve/main/gemma-4-E2B_q4_0-it.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-e2b-it-mmproj.gguf https://huggingface.co/google/gemma-4-E2B-it-qat-q4_0-gguf/resolve/main/gemma-4-E2B-it-mmproj.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-26b_q4_0-it.gguf https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/main/gemma-4-26B_q4_0-it.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-26b-it-mmproj.gguf https://huggingface.co/google/gemma-4-26B-A4B-it-qat-q4_0-gguf/resolve/main/gemma-4-26B-it-mmproj.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-31b_q4_0-it.gguf https://huggingface.co/google/gemma-4-31B-it-qat-q4_0-gguf/resolve/main/gemma-4-31B_q4_0-it.gguf
aria2c -c -x 16 -s 16 -o ./qat/gemma-4-31b-it-mmproj.gguf https://huggingface.co/google/gemma-4-31B-it-qat-q4_0-gguf/resolve/main/gemma-4-31B-it-mmproj.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
