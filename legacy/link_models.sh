
#!/bin/bash

# Define directories
BASE_DIR=$PWD
OPDIR=$BASE_DIR
TARGET_DIR="$OPDIR/all"

# 1. Create the target directory if it doesn't exist
if [ ! -d "$TARGET_DIR" ]; then
    echo "Creating directory: $TARGET_DIR"
    mkdir -p "$TARGET_DIR"
fi
echo "Found existing links:"
find $TARGET_DIR -maxdepth 1 -type l

echo "Sleeping for 10s before deleting existing links"
sleep 10

echo "Clearing existing links"
find $TARGET_DIR -maxdepth 1 -type l -delete

echo "Scanning for .gguf files in $BASE_DIR..."

# 2. Find .gguf files
# -path "$TARGET_DIR" -prune: Tells find to ignore the 'all' folder itself
# -type f: Only look for files
# -name "*.gguf": Only files ending in .gguf
find "$BASE_DIR" -path "$TARGET_DIR" -prune -o -type f -name "*.gguf" -print | while read -r file; do

    # Extract just the filename (e.g., model.gguf)
    filename=$(basename "$file")

    # Define the destination link path
    link_path="$TARGET_DIR/$filename"

    # 3. Create the symlink
    # -s: Symbolic link
    # Check if link already exists to avoid errors
    if [ -e "$link_path" ]; then
        echo "[SKIP] Link already exists: $filename"
    else
        ln -s "$file" "$link_path"
        echo "[LINK] Created: $filename -> $file"
    fi
done

echo "---"
echo "Operation complete. Check contents with: ls -l $TARGET_DIR"
