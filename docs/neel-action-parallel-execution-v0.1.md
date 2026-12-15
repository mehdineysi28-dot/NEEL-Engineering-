# NEEL Action — Parallel Execution v0.1

## Goal

NEEL Action uses GitHub-hosted Actions runners as its first fast execution
backend. It fans independent validation work out to four isolated jobs rather
than waiting for one large Python test job to finish.

## What this slice implements

- Four deterministic Python test shards, scheduled as a GitHub Actions matrix.
- Up to four shards may run at the same time (max-parallel: 4).
- Each shard checks out the same commit into a fresh GitHub-hosted runner,
  installs the same Python and sandbox prerequisites, compiles the code, and
  runs a disjoint set of test modules.
- fail-fast: false lets the remaining shards finish and report their own
  failures when one shard fails.
- The existing integrated workflow continues to run its full-suite gate and
  independent PWA/deployment checks. The parallel workflow is an additional
  fast feedback lane, not a replacement for the full verification gate.
- The shard assignment is deterministic by test module name, so one test
  module is never split across multiple shards.

## Existing local Worker pool

The repository already has a persistent SQLite queue and a process supervisor.
ProcessSupervisor supports a bounded worker pool (1–32 workers), while the
Worker service currently defaults to one process unless NEEL_WORKER_COUNT is
configured. That local pool is separate from GitHub-hosted matrix jobs:
matrix jobs do not share the local SQLite database or filesystem.

Do not raise local worker count blindly. The deployment must first budget CPU,
memory, sandbox processes and database contention, then set NEEL_WORKER_COUNT
to a tested value. A shared queue is not a shared workspace.

## Safety and cost boundaries

- Uses GitHub-hosted ephemeral runners; does not add a persistent self-hosted
  runner.
- Workflow permissions are read-only (contents: read).
- Checkout credentials are not persisted.
- No provider secrets are read or used.
- No generated source is committed or pushed.
- No merge, deployment, paid provider activation or other external write is
  performed by this workflow.
- GitHub account concurrency quotas and runner availability can reduce actual
  parallelism; four is the configured maximum for this workflow, not a promise
  that four runners will always start simultaneously.

## Next stages

1. Measure the four-shard wall-clock time and per-shard duration from real runs.
2. Balance shards using measured test durations rather than module count alone.
3. Add dependency-aware mission fan-out only for independent tasks, with
   explicit artifact handoff and conflict detection.
4. Add a bounded, resource-aware local Worker pool profile after deployment
   CPU/memory limits are measured.
5. Keep final full-suite, sandbox, security and owner-approval gates mandatory.
