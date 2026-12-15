#!/bin/bash
# Download models for AuriAssistant
# Usage: ./download_models.sh [llm|llm-small|stt|tts|all]

set -euo pipefail

command -v wget >/dev/null 2>&1 || { echo "Error: wget is required but not installed."; exit 1; }

MODELS_DIR="$(cd "$(dirname "$0")" && pwd)/models"
LLM_DIR="$MODELS_DIR/llm"
STT_DIR="$MODELS_DIR/stt"
TTS_DIR="$MODELS_DIR/tts"

TARGET="${1:-all}"

create_dirs() {
    mkdir -p "$LLM_DIR" "$STT_DIR" "$TTS_DIR/voices"
}

download_llm() {
    echo "=== Downloading LLM model: Qwen2.5-14B-Instruct Q4_K_M ==="
    echo "Size: ~9 GB"
    local url="https://huggingface.co/bartowski/Qwen2.5-14B-Instruct-GGUF/resolve/main/Qwen2.5-14B-Instruct-Q4_K_M.gguf"
    local out="$LLM_DIR/Qwen2.5-14B-Instruct-Q4_K_M.gguf"
    if [ -f "$out" ]; then
        echo "Already exists: $out (skipping)"
    else
        wget "$url" -O "$out"
    fi
    echo ""
}

download_llm_q5() {
    echo "=== Downloading LLM model: Qwen3-14B Q5_K_M ==="
    echo "Size: ~10.5 GB"
    local url="https://huggingface.co/Qwen/Qwen3-14B-GGUF/resolve/main/Qwen3-14B-Q5_K_M.gguf"
    local out="$LLM_DIR/Qwen3-14B-Q5_K_M.gguf"
    if [ -f "$out" ]; then
        echo "Already exists: $out (skipping)"
    else
        wget "$url" -O "$out"
    fi
    echo ""
}

download_llm_small() {
    echo "=== Downloading LLM model (small): Qwen2.5-7B-Instruct Q4_K_M ==="
    echo "Size: ~4.5 GB"
    local url="https://huggingface.co/bartowski/Qwen2.5-7B-Instruct-GGUF/resolve/main/Qwen2.5-7B-Instruct-Q4_K_M.gguf"
    local out="$LLM_DIR/Qwen2.5-7B-Instruct-Q4_K_M.gguf"
    if [ -f "$out" ]; then
        echo "Already exists: $out (skipping)"
    else
        wget "$url" -O "$out"
    fi
    echo ""
}

download_stt() {
    echo "=== Downloading STT model: Whisper large-v3-turbo ==="
    echo "Size: ~1.5 GB"
    local url="https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin"
    local out="$STT_DIR/ggml-large-v3-turbo.bin"
    if [ -f "$out" ]; then
        echo "Already exists: $out (skipping)"
    else
        wget "$url" -O "$out"
    fi
    echo ""
}

download_tts() {
    echo "=== Downloading TTS model: Kokoro v1.0 (PyTorch) ==="
    echo "Size: ~327 MB"

    local model_url="https://huggingface.co/hexgrad/Kokoro-82M/resolve/main/kokoro-v1_0.pth"
    local model_out="$TTS_DIR/kokoro-v1_0.pth"
    if [ -f "$model_out" ]; then
        echo "Already exists: $model_out (skipping)"
    else
        wget "$model_url" -O "$model_out"
    fi

    echo "--- Downloading voices (EN + ES only) ---"
    local voices_dir="$TTS_DIR/voices"
    mkdir -p "$voices_dir"

    # English (US): af_ = female, am_ = male
    # English (UK): bf_ = female, bm_ = male
    # Spanish:      ef_ = female, em_ = male
    local voices=(
        # American English female
        af_heart af_alloy af_aoede af_bella af_jessica af_kore
        af_nicole af_nova af_river af_sarah af_sky
        # American English male
        am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa
        # British English female
        bf_alice bf_emma bf_isabella bf_lily
        # British English male
        bm_daniel bm_fable bm_george bm_lewis
        # Spanish female
        ef_dora
        # Spanish male
        em_alex em_santa
    )

    local base_url="https://huggingface.co/hexgrad/Kokoro-82M/resolve/main/voices"
    for voice in "${voices[@]}"; do
        local vfile="$voices_dir/${voice}.pt"
        if [ -f "$vfile" ]; then
            echo "  Voice $voice already exists (skipping)"
        else
            echo "  Downloading voice: $voice"
            wget "${base_url}/${voice}.pt" -O "$vfile" || { echo "  WARNING: Failed to download voice $voice"; rm -f "$vfile"; }
        fi
    done
    echo ""
}

create_dirs

case "$TARGET" in
    llm)
        download_llm
        ;;
    llm-q5)
        download_llm_q5
        ;;
    llm-small)
        download_llm_small
        ;;
    stt)
        download_stt
        ;;
    tts)
        download_tts
        ;;
    all)
        download_llm
        download_stt
        download_tts
        ;;
    *)
        echo "Usage: $0 [llm|llm-q5|llm-small|stt|tts|all]"
        echo ""
echo "  llm       - Qwen2.5-14B-Instruct Q4_K_M (~9 GB)"
    echo "  llm-q5    - Qwen3-14B Q5_K_M (~10.5 GB)"
    echo "  llm-small - Qwen2.5-7B-Instruct Q4_K_M (~4.5 GB)"
        echo "  stt       - Whisper large-v3-turbo (~1.5 GB)"
        echo "  tts       - Kokoro v1.0 + EN/ES voices (~355 MB)"
        echo "  all       - Qwen2.5-14B + STT + TTS"
        exit 1
        ;;
esac

echo "=== Done ==="
echo "Models stored in: $MODELS_DIR"
echo ""
echo "Directory structure:"
find "$MODELS_DIR" -type f 2>/dev/null | head -20
echo ""