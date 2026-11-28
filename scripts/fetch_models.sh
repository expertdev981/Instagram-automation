#!/usr/bin/env bash
# Download local model files (Kokoro-82M, Apache-2.0) used by the default TTS tier.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)/data/models/kokoro"
mkdir -p "$DIR"
BASE="https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  if [ ! -s "$DIR/$f" ]; then
    echo "downloading $f"; curl -fL --retry 4 -o "$DIR/$f.part" "$BASE/$f" && mv "$DIR/$f.part" "$DIR/$f"
  fi
done
ls -la "$DIR"
