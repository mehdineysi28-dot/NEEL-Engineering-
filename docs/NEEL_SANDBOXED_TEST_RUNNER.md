# NEEL Sandboxed Test Runner

## Purpose
`SandboxedTestRunner` is a narrow execution adapter over either the existing
`BubblewrapSandbox` or `DockerSandbox`. It adds no shell interface and does
not change either backend's isolation policy. The caller must explicitly
allowlist the Python executable in `SandboxPolicy.allowed_executables`.

## Contract
- Accepts only 1–8 in-memory test files named `test_<identifier>.py`. The
  eight-file ceiling matches the shared sandbox input-file limit.
- Each file is limited to 128 KiB; the complete bundle is limited to 1 MiB.
- Runs a fixed `python -B -m unittest discover` invocation in a fresh sandbox
  workspace. Callers cannot provide command-line arguments or environment.
- Calls `verify_runtime` before execution. If preflight fails, no test process
  is started and no unsandboxed fallback is attempted.
- Docker uses its existing `--network=none`, read-only root and task mount,
  non-root UID, dropped capabilities, no-new-privileges, and resource limits.
  Bubblewrap retains its existing `--unshare-all`, tmpfs root, and resource
  limits.
- Returns a bounded structured report including the selected sandbox backend.
  A nonzero test exit is reported as `failed`; it is not silently retried.

## Important limitation
This runner executes supplied unittest files, but does not yet stage an entire
repository source tree or implement a model-driven patch/repair loop. It is a
building block, not evidence that the full autonomous developer is complete.
The host must have the selected backend and its prerequisites available; a
failed real preflight blocks execution by design.

## Tests
Unit tests mock each sandbox boundary to verify fixed arguments, validation,
preflight ordering, no fallback and status mapping. They do not claim that a
real Docker container or Bubblewrap namespace was created. Real containment
must be verified on a compatible Linux host using backend integration tests.
