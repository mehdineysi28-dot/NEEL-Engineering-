# AuriAssistant

<p align="center">
  <img src="docs/screenshot-home.png" alt="AuriAssistant home screen" width="800">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.12+-blue" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/typescript-5.7-blue" alt="TypeScript 5.7">
  <img src="https://img.shields.io/badge/react-19-61dafb" alt="React 19">
  <img src="https://img.shields.io/badge/fastapi-0.115-009688" alt="FastAPI">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT License">
</p>

**AuriAssistant** is a fully local, GPU-accelerated voice assistant you can run on your own hardware — no cloud, no API keys, no data leaving your machine.

It combines a conversational LLM, speech-to-text, and text-to-speech into a single Docker Compose stack. You chat by typing or by holding a button to speak; the assistant responds in text and reads the answer aloud. Everything — inference, transcription, and synthesis — runs on your GPU.

The goal is to give you a private, low-latency alternative to cloud assistants: think of it as a self-hosted ChatGPT with a voice interface, where you control the model, the voice, the language, and the system prompt.

## Features

- **Chat** with any GGUF-format LLM via `llama-cpp-python` with GPU offloading
- **Speech-to-text** via `whisper.cpp` with CUDA acceleration
- **Text-to-speech** via Kokoro v1.0 with PyTorch + CUDA
- **Streaming** WebSocket chat with real-time token display
- **Voice recording** — hold-to-talk with automatic transcription
- **Multi-language** TTS with 50+ voices across English (US/UK), Spanish, French, Portuguese, Italian, Japanese, Chinese, Hindi
- **Conversation management** — create, edit, compact, and delete conversations
- **Dark-themed** React frontend with Tailwind CSS v4

## Screenshots

| Home | Settings | Chat |
|------|----------|------|
| ![Home](docs/screenshot-home.png) | ![Settings](docs/screenshot-settings.png) | ![Chat](docs/screenshot-chat.png) |

## Architecture

```
┌──────────┐     ┌──────────┐     ┌──────────┐
│  LLM     │     │  STT     │     │  TTS     │
│ :8080    │     │ :8080    │     │ :8080    │
│ llama-   │     │ whisper- │     │ Kokoro   │
│ cpp      │     │ cpp      │     │ PyTorch  │
└────┬─────┘     └────┬─────┘     └────┬─────┘
     │                │                │
     └────────────────┼────────────────┘
                      │
                 ┌────┴─────┐      ┌──────────┐
                 │ Backend  │      │ Frontend │
                 │ :8000    │◄─────│ :3000    │
                 │ FastAPI  │      │ React    │
                 └──────────┘      └──────────┘
```

| Service  | Port (host→container) | Stack                                 |
|----------|----------------------|---------------------------------------|
| frontend | `3000→80`            | React + Vite + Tailwind (nginx)       |
| backend  | `8000→8000`          | FastAPI + SQLAlchemy async (SQLite)   |
| llm      | `8081→8080`          | FastAPI + llama-cpp-python (GGUF)     |
| stt      | `8082→8080`          | whisper.cpp binary (C++, GPU)         |
| tts      | `8083→8080`          | FastAPI + Kokoro (PyTorch)            |

Frontend proxies `/api/*` to backend via nginx. Backend depends on healthy llm/stt/tts. Each model service requires an NVIDIA GPU.

## Requirements

- **Docker** & **Docker Compose** with NVIDIA GPU support (`nvidia-container-toolkit`)
- **NVIDIA GPU** with ≥8 GB VRAM (14B model at Q4_K_M + whisper turbo + Kokoro)
- **~15 GB** disk space for models (LLM ~9 GB, STT ~1.5 GB, TTS ~350 MB)
- **Python** ≥3.12 (for local development)

## Quick Start

```bash
# Clone
git clone https://github.com/your-username/AuriAssistant.git
cd AuriAssistant

# Download models (~15 GB total)
./download_models.sh all

# Start all services
docker compose up --build
```

Open `http://localhost:3000`

### Model download options

```bash
./download_models.sh llm        # Qwen2.5-14B-Instruct Q4_K_M (~9 GB)
./download_models.sh llm-small  # Qwen2.5-7B-Instruct Q4_K_M (~4.5 GB)
./download_models.sh llm-q3     # Qwen3-14B Q5_K_M (~10.5 GB)
./download_models.sh stt        # Whisper large-v3-turbo (~1.5 GB)
./download_models.sh tts        # Kokoro v1.0 + voices (~350 MB)
./download_models.sh all        # Everything
```

Models are stored in `./models/` (gitignored). Backend data goes into `./data/` (gitignored).

## Configuration

Copy `.env.example` to `.env` and customize:

```bash
cp .env.example .env
```

| Variable              | Default                            | Description                     |
|-----------------------|------------------------------------|---------------------------------|
| `DEFAULT_LLM_MODEL`   | `Qwen2.5-14B-Instruct-Q4_K_M`     | Default GGUF model              |
| `DEFAULT_LANGUAGE`    | `es`                               | Default UI/TTS language         |
| `DEFAULT_TTS_VOICE`   | `ef_dora`                          | Default TTS voice               |
| `DEFAULT_SYSTEM_PROMPT`| `Eres un asistente útil...`       | System prompt for new chats     |
| `DEFAULT_TEMPERATURE` | `0.7`                              | LLM sampling temperature        |
| `DEFAULT_LLM_CTX_SIZE`| `8192`                             | Context window size             |

For local development outside Docker, set `LLM_MODEL_URL`, `STT_MODEL_URL`, `TTS_MODEL_URL` to point at running model services.

## API

Backend exposes REST + WebSocket at `http://localhost:8000`. Swagger UI at `/docs`.

| Endpoint                          | Description              |
|-----------------------------------|--------------------------|
| `POST /api/chat/completions`      | Non-streaming chat       |
| `GET /api/chat/ws`               | WebSocket streaming chat |
| `POST /api/audio/transcribe`     | STT (multipart upload)   |
| `POST /api/audio/synthesize`     | TTS → WAV                |
| `POST /api/audio/synthesize/stream` | TTS streaming PCM     |
| `CRUD /api/conversations`        | Conversation management  |
| `GET /api/models/llm`            | List available LLMs      |
| `POST /api/models/llm/load`      | Load a model             |
| `POST /api/models/llm/unload`    | Unload current model     |

### WebSocket streaming

Connect to `ws://localhost:8000/api/chat/ws`, send a `ChatRequest` as JSON, receive streaming deltas:

```json
{"type": "info", "conversation_id": 1}
{"type": "token", "content": "Hola"}
{"type": "token", "content": ", ¿cómo"}
{"type": "done", "latency_ms": 1234, "conversation_id": 1}
```

## Development

```bash
# Backend
cd backend
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend
npm install
npm run dev          # Dev server at :5173, proxies /api to :8000

# Testing
cd backend && python -m pytest
```

### Adding custom GGUF models

Place any `.gguf` file in `models/llm/`. The LLM service auto-discovers models.

### TTS voice codes

Voice IDs encode language and gender: `{lang}{gender}_{name}` (e.g. `ef_dora` = Español Female Dora, `am_adam` = American Male Adam).

## License

MIT — see [LICENSE](LICENSE) for details.
