#!/bin/sh
set -e

MODEL="${WHISPER_MODEL:-/models/ggml-large-v3-turbo.bin}"
THREADS="${WHISPER_THREADS:-4}"
LANGUAGE="${WHISPER_LANGUAGE:-es}"
BEAM_SIZE="${WHISPER_BEAM_SIZE:-3}"
BEST_OF="${WHISPER_BEST_OF:-3}"

EXTRA_ARGS=""
if [ "${WHISPER_NO_TIMESTAMPS:-1}" = "1" ]; then
    EXTRA_ARGS="$EXTRA_ARGS --no-timestamps"
fi

exec whisper-server \
    --model "$MODEL" \
    --host 0.0.0.0 \
    --port 8080 \
    --threads "$THREADS" \
    --language "$LANGUAGE" \
    --convert \
    --beam-size "$BEAM_SIZE" \
    --best-of "$BEST_OF" \
    $EXTRA_ARGS