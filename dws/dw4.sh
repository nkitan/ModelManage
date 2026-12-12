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

hf download lhmd/TriSplat --local-dir ./3D/trisplat
git clone https://github.com/NVlabs/Sana.git ./video/Sana
git clone https://github.com/XiaokunFeng/MIGA.git ./video/MIGA
hf download VideoCrafter/VideoCrafter2 --local-dir ./video/videocrafter2
git clone https://github.com/ernie-research/NAVA.git ./video/NAVA
aria2c -c -x 16 -s 16 -o ./vision/NAVA/nava.safetensors https://huggingface.co/baidu/NAVA/resolve/main/NAVA.safetensors
aria2c -c -x 16 -s 16 -o ./vision/NAVA/nava_fp8.safetensors https://huggingface.co/baidu/NAVA/resolve/main/NAVA_fp8.safetensors
aria2c -c -x 16 -s 16 -o ./vision/NAVA/config.json https://huggingface.co/baidu/NAVA/resolve/main/config.json
aria2c -c -x 16 -s 16 -o ./vision/NAVA/readme.md https://huggingface.co/baidu/NAVA/resolve/main/README.md
aria2c -c -x 16 -s 16 -o ./vision/NAVA/example_prompts.jsonl https://huggingface.co/baidu/NAVA/resolve/main/example_prompts.jsonl
aria2c -c -x 16 -s 16 -o ./vision/NAVA/nava.yaml https://huggingface.co/baidu/NAVA/resolve/main/nava.yaml
aria2c -c -x 16 -s 16 -o ./world/PhysX-Omni/physx-Omni.Q8_0.gguf https://huggingface.co/mradermacher/PhysX-Omni-GGUF/resolve/main/PhysX-Omni.Q8_0.gguf
aria2c -c -x 16 -s 16 -o ./world/PhysX-Omni/physx-Omni.Q6_K.gguf https://huggingface.co/mradermacher/PhysX-Omni-GGUF/resolve/main/PhysX-Omni.Q6_K.gguf
git clone https://github.com/physx-omni/PhysX-Omni.git ./world/PhysX-Omni/PhysX-Omni
git clone https://github.com/Roblox/cube.git ./world/CubePart/cube
hf download Roblox/cubepart --local-dir ./world/CubePart/cubepart
git clone https://github.com/rajabi2001/sega.git ./upscale/sega
hf download ControlLight/ControlLight --local-dir ./image/controllight

# Keep tmux window open for 10 seconds after completion to see the final logs
sleep 10
#umount /dev/sda1
#sleep 10
#shutdown now
