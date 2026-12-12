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

hf download rednote-hilab/dots.tts-soar --local-dir ./tts/dots.tts-soar
hf download Multilingual-Multimodal-NLP/LoopCoder-V2 --local-dir ./coder/loopcoder-v2
aria2c -c -x 16 -s 16 -o ./coder/vibethinker-3b-Agentic.Q8_0.gguf https://huggingface.co/mradermacher/VibeThinker-3B-Agentic-GGUF/resolve/main/VibeThinker-3B-Agentic.Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./coder/vibethinker-3B.Q8_0.gguf https://huggingface.co/mradermacher/VibeThinker-3B-GGUF/resolve/main/VibeThinker-3B.Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./coder/vibethinker-3b-heretic.Q8_0.gguf https://huggingface.co/mradermacher/VibeThinker-3B-heretic-GGUF/resolve/main/VibeThinker-3B-heretic.Q8_0.gguf

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
