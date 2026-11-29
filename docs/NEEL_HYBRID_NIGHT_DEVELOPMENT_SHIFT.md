# NEEL Hybrid Night Development Shift

## Purpose

This is a manual, review-only, offline-first shift for the existing NEEL repository. It is restricted to `feature/neel-independent-developer-runtime-v0.1`, has a **360-minute maximum job timeout**, and performs useful work without artificial sleep loops.

The six phases are:

1. Record the checked-out SHA and a small repository inventory.
2. Compile Python sources, tests and scripts; install the local package without dependencies.
3. Run the complete deterministic Python unit test suite.
4. Validate PWA JavaScript syntax and required static assets.
5. Optionally run the existing deterministic Docker sandbox/network-isolation proof.
6. Check whether the three already-configured provider settings exist, without printing values, making a request, or activating a provider; then produce a report and SHA-256 manifest.

## Important runtime behavior

- 360 minutes is a hard upper bound for one GitHub-hosted job, not a target to fill with artificial waiting. The workflow ends when its defined useful work is complete.
- No `sleep`, idle loop, repeated test loop, or fake development activity is used to consume minutes.
- The provider preflight only detects whether the existing `NEEL_MODEL_ENDPOINT`, `NEEL_MODEL_API_KEY`, and `NEEL_MODEL_NAME` settings are present. It never calls the endpoint, changes secrets, enables billing, or selects a paid service.
- The Docker proof uses the repository's deterministic offline fixture. It is not a real model round-trip and must not be reported as AI-generated development.
- The workflow has read-only repository permissions and checkout credentials are not persisted.
- It does not apply patches to the checkout, commit, push, merge, deploy, install optional dependencies, or modify protected branches.
- Individual validation phases are allowed to fail without suppressing later evidence collection. Their outcomes are reported separately; skipped work is not counted as passed.

## Run

1. Open the repository's Actions tab.
2. Select **NEEL Hybrid Night Development Shift**.
3. Select branch `feature/neel-independent-developer-runtime-v0.1`.
4. Start the workflow. The Docker proof is enabled by default and can be disabled.
5. After completion, download the `neel-hybrid-night-shift-<run_id>` artifact and inspect `shift-report.json`, test logs, provider preflight and Docker proof evidence.

The workflow must be started by an authorized user from GitHub Actions. This assistant's connected GitHub tools can prepare and commit workflow source files to the approved feature branch, but do not expose a workflow-dispatch action in this session; therefore the workflow is **prepared, not started**, until the owner starts it in GitHub.

## Safety and scope

PR #37 must remain open and Draft. No changes to `main` or the PR base branch are permitted. No automatic commit/push by the runtime, merge, deployment, paid provider, new secret, or permission escalation is allowed.
