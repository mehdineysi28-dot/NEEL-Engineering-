# NEEL Independent Developer Runtime v0.1

## Implemented

This first executable development-agent slice:
1. scans a bounded allowlist of UTF-8 source, test and documentation files;
2. excludes secrets, databases, virtual environments, symlinks and workflow files;
3. creates a fresh private copy in a separate isolated workspace;
4. calls an explicitly configured HTTPS OpenAI-compatible chat-completions provider;
5. validates a strict JSON patch schema and file/path/size limits;
6. applies complete-file replacements only inside the marked isolated workspace;
7. returns a report that explicitly records execution and tests as not run.

## Configuration

Configure these values only in a trusted deployment secret store:
- NEEL_MODEL_ENDPOINT: HTTPS chat-completions endpoint.
- NEEL_MODEL_API_KEY: provider credential.
- NEEL_MODEL_NAME: model identifier.
- NEEL_MODEL_TIMEOUT_SECONDS: optional integer from 1 to 120.

No provider is configured by default. Without endpoint, key and model, the agent
returns provider_unavailable. CI uses a mock provider and needs no paid API key.
Never commit credentials to Git.

## Python API

Import IndependentDeveloper from neel_core.independent_developer.
Construct it with a ModelProvider, or use IndependentDeveloper.from_env().
Call prepare_mission(request, source_repository, isolated_workspace).
The destination must not already exist. The original source checkout is never
modified. The workspace is a private copy and remains untrusted until reviewed.

## Explicitly not implemented

This runtime does not execute generated code, run tests, commit, push, create a
pull request, merge, or deploy. Those capabilities require separate verified
sandbox and owner-approval integrations. No workflow write permissions are
granted by this change.

## Next stages

1. Integrate with authenticated mission API and persistent queue.
2. Add a dedicated verified sandbox execution adapter and containment tests.
3. Add allowlisted test execution inside that sandbox with bounded retries.
4. Generate reviewable diffs and evidence reports.
5. Connect owner approval to a narrowly scoped branch/PR writer.
6. Add lifecycle persistence, cancellation, recovery and PWA status display.

Do not enable later stages by toggling a flag alone. Each needs implementation,
tests and host-level security evidence.
