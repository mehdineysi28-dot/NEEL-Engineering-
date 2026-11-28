# NEEL Bridge v0.1

Minimal authenticated task-ingress service for the existing NEEL Engineering project.

## Requirements
- Python 3.10+
- Standard library only

## Run
Set a long random secret outside the repository, then:

```bash
export NEEL_BRIDGE_SECRET='replace-with-a-long-random-secret'
export NEEL_BRIDGE_HOST='127.0.0.1'
export NEEL_BRIDGE_PORT='8765'
python server.py
```

The default bind address is loopback. For remote access, deploy behind a TLS-terminating reverse proxy and firewall; do not expose this HTTP listener directly to the public internet.

## Authentication
Signed requests use:
- `X-NEEL-Timestamp`: Unix seconds (±300 seconds by default)
- `X-NEEL-Nonce`: unique random value (max 128 chars)
- `X-NEEL-Signature`: lowercase hex HMAC-SHA256
- `Idempotency-Key`: unique request key

The signature is HMAC-SHA256 over UTF-8:
`METHOD\nPATH\nTIMESTAMP\nNONCE\nSHA256_HEX(BODY)`

The nonce and idempotency records are persisted in SQLite. Secrets must be delivered through environment/secret management, never committed.

## Endpoints
- `GET /health`: liveness check; intentionally returns no secrets or system details.
- `POST /v1/tasks`: authenticated task intake. JSON schema:
  `{"task_type":"engineering.request|development.request|system.status","payload":{}}`

The endpoint validates and queues requests in SQLite. **It does not execute tasks or connect to NEEL Core yet.** A separately permissioned worker/adapter is required before queued work can run. This is deliberate: no arbitrary shell, Python, filesystem, or network execution is exposed by the bridge.

## Tests
From this directory:
`python -m unittest discover -s tests -v`

## Current limitations
- No TLS termination in the process; use a trusted reverse proxy.
- No production rate limiter yet; apply reverse-proxy limits before internet exposure.
- Queue processing and authenticated task-status retrieval are not implemented.
- Deploy with a dedicated OS account and restricted filesystem permissions.
