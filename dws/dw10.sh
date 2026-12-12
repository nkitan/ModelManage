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

git clone https://github.com/baidu/Unlimited-OCR ./ocr/Unlimited-OCR/Unlimited-OCR
aria2c -c -x 16 -s 16 -o ./ocr/Unlimited-OCR/unlimited-ocr-Q8_0.gguf https://huggingface.co/sahilchachra/Unlimited-OCR-GGUF/resolve/main/Unlimited-OCR-Q8_0.gguf
git clone https://github.com/StarTrail-org/PixelRAG ./rag/PixelRAG/PixelRAG
aria2c -c -x 16 -s 16 -o ./rag/PixelRAG/2606.28344 https://arxiv.org/pdf/2606.28344
git clone https://github.com/microsoft/SkillOpt ./planning/SkillOpt/SkillOpt
aria2c -c -x 16 -s 16 -o ./planning/SkillOpt/2605.23904 https://arxiv.org/pdf/2605.23904
aria2c -c -x 16 -s 16 -o ./planning/PDDL-Instruct/2509.13351 https://arxiv.org/pdf/2509.13351
git clone https://github.com/ParallelLLC/symbolic-planning ./planning/PDDL-Instruct/symbolic-planning
git clone https://github.com/opendataloader-project/opendataloader-pdf ./tools/opendataloader-pdf/opendataloader-pdf
git clone https://github.com/abhigyanpatwari/GitNexus ./tools/GitNexus/GitNexus
aria2c -c -x 16 -s 16 -o ./llm/FastContext-1/2606.14066v3 https://arxiv.org/pdf/2606.14066v3
aria2c -c -x 16 -s 16 -o ./llm/FastContext-1/fastcontext-1.0-4b-SFT.Q8_0.gguf https://huggingface.co/mradermacher/FastContext-1.0-4B-SFT-GGUF/resolve/main/FastContext-1.0-4B-SFT.Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./agentic/Qwen3.6-27B/qwen3.6-27b-mtp-pi-reasoning-Q8_0.gguf https://huggingface.co/bytkim/Qwen3.6-27B-MTP-pi-reasoning-GGUF/resolve/main/Qwen3.6-27B-MTP-pi-reasoning-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./agentic/Qwythos-9B/qwythos-9b-claude-mythos-5-1m-Q6_K.gguf https://huggingface.co/empero-ai/Qwythos-9B-Claude-Mythos-5-1M-GGUF/resolve/main/Qwythos-9B-Claude-Mythos-5-1M-Q6_K.gguf
aria2c -c -x 16 -s 16 -o ./agentic/Qwythos-9B/qwythos-9b-claude-mythos-5-1m-mmproj-Qwythos-9B-Claude-Mythos-5-1M-F16.gguf https://huggingface.co/empero-ai/Qwythos-9B-Claude-Mythos-5-1M-GGUF/resolve/main/mmproj-Qwythos-9B-Claude-Mythos-5-1M-F16.gguf
aria2c -c -x 16 -s 16 -o ./agentic/Ornith/ornith-1.0-35b-Q8_0.gguf https://huggingface.co/deepreinforce-ai/Ornith-1.0-35B-GGUF/resolve/main/ornith-1.0-35b-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./agentic/Ornith/ornith-1.0-9b-Q6_K.gguf https://huggingface.co/deepreinforce-ai/Ornith-1.0-9B-GGUF/resolve/main/ornith-1.0-9b-Q6_K.gguf
aria2c -c -x 16 -s 16 -o ./coder/Qwopus3.6/qwopus3.6-27b-coder-mtp-Q8_0.gguf https://huggingface.co/Jackrong/Qwopus3.6-27B-Coder-MTP-GGUF/resolve/main/Qwopus3.6-27B-Coder-MTP-Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./audio/Audex-2B/2607.05196 https://arxiv.org/pdf/2607.05196
hf download nvidia/Nemotron-Labs-Audex-2B --local-dir ./audio/Audex-2B/nemotron-labs-audex-2b

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
umount /dev/sdb1
sleep 10
shutdown now
