#!/data/data/com.termux/files/usr/bin/bash
set -Eeuo pipefail

MODEL_DIR="$HOME/cactus-android/models"
MODEL="$MODEL_DIR/qwen2.5-0.5b-instruct-q4_k_m.gguf"
PART="$MODEL.part"

MODEL_URL="https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf"
EXPECTED_SHA="74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db"

fail() {
    echo "ERROR: $1" >&2
    exit 1
}

command -v curl >/dev/null 2>&1 || fail "curl is missing."
command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is missing. Install coreutils first."

mkdir -p "$MODEL_DIR"

echo "========== CHECKING EXISTING QWEN MODEL =========="

if [ -f "$MODEL" ]; then
    ACTUAL_SHA="$(sha256sum "$MODEL" | cut -d ' ' -f 1)"
    if [ "$ACTUAL_SHA" = "$EXPECTED_SHA" ]; then
        echo "Qwen model already exists and checksum is correct."
        echo "No download needed."
        exit 0
    fi
    fail "Existing model checksum is incorrect. It has NOT been changed."
fi

echo "========== DOWNLOADING QWEN MODEL =========="
echo "An incomplete download will be retained for resuming."

touch "$PART"

curl --fail --location --retry 3 --retry-delay 2 \
    --continue-at - \
    --output "$PART" \
    "$MODEL_URL" || fail "Download interrupted. Run this script again to resume."

echo "========== VERIFYING SHA-256 =========="

ACTUAL_SHA="$(sha256sum "$PART" | cut -d ' ' -f 1)"

if [ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]; then
    rm -f "$PART"
    fail "Checksum mismatch. Incomplete or invalid download removed."
fi

mv "$PART" "$MODEL"

echo "SUCCESS: Qwen model downloaded and verified."
echo "Model: $MODEL"
