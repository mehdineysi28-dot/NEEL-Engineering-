# NEEL Independent Developer — mission runner

## What this workflow does

The manually dispatched workflow accepts one bounded mission, calls the configured OpenAI-compatible HTTPS model endpoint, inspects only the repository allowlist, and creates a patch proposal in a fresh isolated workspace. The proposal and a JSON report are uploaded as a short-lived Actions artifact for owner review.

## Required repository Actions secrets

Configure these only if a provider is available and permitted:

- `NEEL_MODEL_ENDPOINT`: HTTPS chat-completions-compatible endpoint.
- `NEEL_MODEL_API_KEY`: provider credential.
- `NEEL_MODEL_NAME`: model identifier.

Never put credentials in workflow inputs, source files, artifacts, issues, or logs. If any secret is missing, the run fails closed with `provider_unavailable`. This repository does not assume any provider is free.

## Run

1. Open Actions → NEEL Independent Developer Mission.
2. Select branch `feature/neel-independent-developer-runtime-v0.1`.
3. Choose Run workflow and enter one task (1–4000 characters).
4. Download the generated proposal artifact and review its report and file changes.


## Local model mode (no cloud API key)

The runner supports an explicit local OpenAI-compatible endpoint for a model server running on the same host as NEEL.

Set these environment variables on the machine that runs NEEL:

- `NEEL_MODEL_PROVIDER=local`
- `NEEL_LOCAL_MODEL_NAME=<model identifier served by the local runtime>`
- Optional: `NEEL_LOCAL_MODEL_ENDPOINT=http://127.0.0.1:11434/v1/chat/completions` (default)
- Optional: `NEEL_LOCAL_MODEL_TOKEN` only if the local server itself requires a token.
- Optional: `NEEL_LOCAL_MODEL_TIMEOUT_SECONDS=120`

The local adapter accepts only loopback hosts (`localhost`, `127.0.0.1`, or `::1`), rejects remote hosts, URL credentials, query strings, fragments and redirects, and does not send an Authorization header unless a local token is explicitly configured. It uses the OpenAI-compatible chat-completions request/response shape. Confirm the selected local runtime exposes that API shape before use.

Example (after starting a compatible local model server and loading a model):

```sh
export NEEL_MODEL_PROVIDER=local
export NEEL_LOCAL_MODEL_NAME=qwen-coder
python scripts/neel_independent_developer.py --mission "Review the existing tests and propose a small safe improvement" --output neel-local-proposal
```

This command must run on the same host as the local model server. A GitHub-hosted Actions runner cannot reach a model server bound to the user's phone or computer at `127.0.0.1`; selecting local mode in that remote runner would correctly fail closed. GitHub Actions remains suitable for offline-independent CI checks, while local model inference runs on an owner-controlled host. Local mode never falls back to a cloud provider when the local model is unavailable.

The adapter only generates a reviewable patch proposal under the existing policy. It does not enable automatic execution, Git writes, commits, pushes, merges or deploys. No model is downloaded or started automatically by NEEL.

## Current safety boundary

This is a proposal generator, not yet a fully autonomous coding agent. It does not execute model-generated code, run generated tests, install model-suggested dependencies, write to the checkout, commit, push, create/merge a PR, or deploy. Workflow permissions are read-only and checkout credentials are not persisted. Do not enable write permissions or automatic commits as a shortcut.

## Required next engineering milestones

1. Implement a verified OS-level sandbox adapter (network disabled, non-root, read-only base, bounded CPU/memory/PIDs/disk/time/output, ephemeral workspace). Fail closed if containment probes fail.
2. Add a test runner that accepts only repository-owned allowlisted test commands; do not execute arbitrary model-provided shell commands.
3. Add a bounded repair loop (maximum three attempts), each attempt revalidated and executed only inside the verified sandbox.
4. Generate a unified diff, checksums, test evidence, and audit record.
5. Add an owner-authenticated approval gate before any Git write. The default remains no commit/push/merge/deploy.
6. Add adversarial tests for prompt injection in source files, symlinks, path traversal, oversized output, secret-like content, malicious tests, timeouts, and sandbox escape attempts.

A successful workflow run only proves that this proposal-generation pipeline completed; it does not prove sandbox containment or autonomous repair.
