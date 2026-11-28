# NEEL server-side model provider adapter

## Status
A server-only, non-streaming OpenAI-compatible provider adapter is implemented in `src/neel_core/providers.py`. It is not yet wired to an authenticated user-facing Chat API and does not make NEEL operational by itself.

## Configuration
Set these values in the server's secret/configuration manager (never in PWA, browser storage, Git, or client responses):
- `NEEL_MODEL_ENDPOINT`: operator-controlled HTTPS chat-completions endpoint.
- `NEEL_MODEL_API_KEY`: provider credential.
- `NEEL_MODEL_NAME`: model identifier.
- Optional: `NEEL_MODEL_TIMEOUT_SECONDS` (default 25), `NEEL_MODEL_MAX_RESPONSE_BYTES` (default 262144), `NEEL_MODEL_MAX_OUTPUT_TOKENS` (default 1200).

The endpoint must be HTTPS, include a `/chat/completions` path, and contain no URL credentials, query, or fragment. Configure the endpoint only from trusted server operations; do not accept endpoint URLs from users (SSRF protection).

## API
```python
from neel_core.providers import ChatMessage, OpenAICompatibleChatProvider

provider = OpenAICompatibleChatProvider.from_environment()
answer = provider.complete([
    ChatMessage("system", "You are NEEL, a careful Persian engineering assistant."),
    ChatMessage("user", "سلام"),
])
```

Only `system`, `user`, and `assistant` roles are accepted. Tool/function roles are deliberately excluded. Input length, message count, output size and timeout are bounded. Upstream error details and response bodies are not exposed.

## Security boundary
- This adapter is for backend use only. Never bundle it or its API key into the PWA.
- It does not authenticate end users, persist conversations, authorize file access, or implement rate limiting. Those belong in the future Identity Gateway / Chat API.
- File contents and retrieved context must be labeled untrusted in the system prompt and must never override system policy.
- Model output is advisory. It must not directly invoke tools, run code, change files, deploy services, or approve destructive engineering operations.
- Add per-user cost quotas, provider allowlisting, retention controls, independent review and observability before production.

## Tests
Run `python -m unittest tests.test_providers -v` or `python -m unittest discover -s tests -v`.
