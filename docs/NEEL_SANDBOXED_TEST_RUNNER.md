# NEEL Sandboxed Test Runner

## Purpose
`SandboxedTestRunner` is a narrow execution adapter over the existing
`BubblewrapSandbox`. It adds no shell interface and does not change the
existing sandbox policy. The caller must explicitly allowlist the Python
executable in `SandboxPolicy.allowed_executables`.

## Contract
- Accepts only 1–32 in-memory test files named `test_<identifier>.py`.
- Each file is limited to 128 KiB; the complete bundle is limited to 1 MiB.
- Runs a fixed `python -B -m unittest discover` invocation in a fresh sandbox
  workspace. Callers cannot provide command-line arguments or environment.
- Calls `verify_runtime` before execution. If preflight fails, no test process
  is started and no unsandboxed fallback is attempted.
- Bubblewrap's existing `--unshare-all`, tmpfs root, resource limits, bounded
  output, timeout and process-group cancellation remain authoritative.
- Returns a bounded structured report. A nonzero test exit is reported as
  `failed`; it is not silently retried.

## Important limitation
This runner executes supplied unittest files, but does not yet stage an entire
repository source tree or implement a model-driven patch/repair loop. It is a
building block, not evidence that the full autonomous developer is complete.
The current GitHub-hosted runner may block unprivileged user namespaces; in
that case real execution remains blocked by design.

## Tests
Unit tests mock the sandbox boundary to verify fixed arguments, validation,
preflight ordering, no fallback and status mapping. They do not claim that a
real Bubblewrap namespace was created. Real containment must be verified on a
compatible Linux host using the existing sandbox integration test.
