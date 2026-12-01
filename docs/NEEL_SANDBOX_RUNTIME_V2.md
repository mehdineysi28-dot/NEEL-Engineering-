# NEEL Sandbox and Runtime v2

## Execution contract

The Advanced Independent Developer prepares a review-only patch in a workspace
outside the source checkout. A separate execution backend may run explicitly
selected generated Python files only after policy validation and successful
sandbox preflight. Results are returned to the Worker as bounded stdout/stderr,
exit status, timeout/cancellation flags and source hashes.

## Docker backend

`neel_core.docker_sandbox.DockerSandbox` is the preferred backend for a
dedicated Linux host/CI runner with a trusted Docker daemon and a pre-pulled,
reviewed Python image. It enforces:

- no network (`--network=none`);
- read-only container root and read-only task bind mount;
- non-root UID/GID (65534 by default);
- all Linux capabilities dropped and no-new-privileges;
- bounded memory, swap, CPU time, PID count, file size, open files and wall time;
- private noexec/nosuid/nodev tmpfs for temporary files;
- no host secrets, source checkout, queue database or Docker socket mounted
  into the task container;
- process-group cancellation and explicit container removal on timeout;
- fail-closed behavior if Docker, its daemon, the image or container startup is
  unavailable.

The Python executable in the task request is only an allowlist assertion. The
container uses its fixed `/usr/local/bin/python3` interpreter. Model output
cannot select an image, entrypoint, mounts, capabilities, network mode or
Docker arguments.

## Bubblewrap backend

Bubblewrap remains available as an explicitly selected alternative for Linux
hosts that permit the required namespaces. It is not silently selected as a
fallback when Docker fails, and Docker is not silently selected when
Bubblewrap fails. Backend selection is explicit through
`NEEL_SANDBOX_BACKEND=docker|bubblewrap`.

## Deployment boundary

The Docker backend requires access to a trusted Docker daemon from the Worker
host process. Do not mount `/var/run/docker.sock` into an untrusted task
container or into the application Worker container merely to make this work:
control of that socket is effectively host-level authority. A containerized
production Worker without an approved host-side executor must keep sandbox
execution disabled/fail-closed until a separately isolated executor service
or dedicated VM is provisioned.

The GitHub Actions proof runs on the hosted runner host, pulls the configured
Python image, then starts disposable locked-down task containers. Passing this
proof validates that runner's Docker execution path; it does not prove a
production host has the same daemon, kernel or policy.

## Owner and model boundaries

This runtime does not configure the model provider. Missing
`NEEL_MODEL_ENDPOINT`, `NEEL_MODEL_API_KEY` or `NEEL_MODEL_NAME` continues
to block real model-generated patches. Deterministic fixtures are tests only.
No automatic Git write, commit, push, merge or deployment is enabled.
