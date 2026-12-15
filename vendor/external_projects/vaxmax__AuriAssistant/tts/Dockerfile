FROM nvidia/cuda:12.8.1-devel-ubuntu24.04 AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.12 python3.12-venv python3.12-dev python3-pip \
    build-essential cmake git espeak-ng libespeak-ng-dev curl && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt && \
    PIP_BREAK_SYSTEM_PACKAGES=1 python3.12 -m spacy download en_core_web_sm

COPY kokoro_engine.py .
COPY server.py .

FROM nvidia/cuda:12.8.1-runtime-ubuntu24.04

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.12 libpython3.12 espeak-ng libespeak-ng1 curl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /usr/lib/python3.12 /usr/lib/python3.12
COPY --from=builder /usr/local/lib/python3.12 /usr/local/lib/python3.12
COPY --from=builder /usr/local/bin/uvicorn /usr/local/bin/uvicorn
COPY --from=builder /app/kokoro_engine.py /app/kokoro_engine.py
COPY --from=builder /app/server.py /app/server.py

WORKDIR /app

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=10s --retries=5 --start-period=60s \
    CMD curl -f http://localhost:8080/health || exit 1

CMD ["python3.12", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8080"]