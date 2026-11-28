# NEEL Sandboxed Python Worker (Draft)

This document describes the opt-in `sandbox_python` task operation added on
`feature/sandboxed-python-worker-v0.1`. It is not enabled in production by
this change and does not replace the existing owner-gated development lifecycle.

## Request path

1. An authenticated owner submits `operation=sandbox_python` to
   `POST /api/v1/tasks` using the existing session, Origin and CSRF checks.
2. The API validates a single `code` string (UTF-8, non-empty, at most 32 KiB)
   and enqueues it in the owner-scoped durable task queue.
3. The registered Worker handler invokes `BubblewrapSandbox` with the fixed
   `sys.executable` interpreter. There is no shell command construction and
   no unsandboxed fallback.
4. The result is stored in the task result and can be read through the existing
   owner-scoped task status endpoint.

## Fixed execution policy

| Control | Value |
| --- | --- |
| Executable | Worker Python interpreter only |
| Python flags | `-I -S -B` |
| Source size | 32 KiB maximum |
| Wall-clock timeout | 15 seconds |
| CPU time | 10 seconds |
| Address-space limit | 256 MiB |
| Processes | 8 maximum |
| Open files | 32 maximum |
| Output | 64 KiB per captured stream |
| Network | Disabled with Bubblewrap's unshared namespaces |
| Filesystem | Minimal read-only `/usr` runtime plus private ephemeral task workspace |
| Secrets and queue DB | Not mounted into the sandbox namespace |

The worker expects Bubblewrap (`bwrap`) and `prlimit`. The executable must
resolve under `/usr`; otherwise policy validation rejects it. The workspace
defaults to `$NEEL_STATE_DIR/sandbox` and can be overridden with
`NEEL_SANDBOX_WORKSPACE`.

## Fail-closed behavior

- Missing Bubblewrap or `prlimit`, and host-kernel denial of the required unprivileged user namespace, produce `sandbox_unavailable`.
- Sandbox policy errors are also terminal and are not retried.
- Python syntax/runtime failures return the process exit code and bounded
  stderr; they are not treated as successful engineering results.
- Worker lease loss or owner cancellation prevents a stale result from being
  committed. Cancellation is cooperative at the Worker boundary; the hard
  sandbox timeout remains 15 seconds.

## Validation before enabling on a real host

1. Build and start the isolated Worker image on the intended Linux deployment
   host with Bubblewrap and `prlimit` installed.
2. Verify unprivileged user namespaces are available to the Worker service
   account. Do not run the Worker as root merely to bypass a host restriction.
3. Run the real Bubblewrap integration test:
   `NEEL_RUN_SANDBOX_INTEGRATION=1 python -m unittest discover -s tests -p 'test_sandbox.py' -v`.
4. Confirm a normal Python task completes, a timeout is reported, network access
   is unavailable, host files are invisible, and the task workspace is removed.
5. Keep the Worker on a private network and behind the existing authenticated
   API. Do not expose the queue database, Worker control socket or state volume.
6. Run a separate security review before accepting code from untrusted users or
   enabling multi-tenant/public execution.

## Scope and limitations

This is a first execution adapter, not a full autonomous coding agent. It does
not yet give the agent repository/workspace write access, apply patches, commit,
push, deploy, or bypass the owner-approval lifecycle. The sandbox is a process
isolation layer; for hostile multi-tenant workloads, use a separately hardened
container or VM boundary with deployment-specific seccomp, cgroups and network
policy. A green CI run does not prove Bubblewrap works on every deployment
kernel: the current CI environment skips the real namespace test when the host
blocks unprivileged user namespaces.
