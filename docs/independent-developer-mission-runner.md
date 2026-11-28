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
