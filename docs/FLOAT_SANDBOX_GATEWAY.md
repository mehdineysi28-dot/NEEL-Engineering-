# NEEL Floot Sandbox Gateway (Draft)

## Purpose

This gateway connects the existing Floot Sandbox page to the existing NEEL
Worker queue. It does not create a second runner and does not execute Python
inside the web process.

## Request path

1. Floot's server-side endpoint authenticates the signed-in app administrator.
2. Floot sends the source to `https://<NEEL_DOMAIN>/api/v1/sandbox/execute`
   with a server-only Bearer token.
3. NEEL validates the token using constant-time comparison and enqueues the
   allowlisted `sandbox_python` operation under a dedicated gateway owner.
4. The existing Worker claims the task and invokes Bubblewrap with the fixed
   Python interpreter and existing resource limits.
5. The gateway waits up to 22 seconds for the queue result and returns bounded
   output, execution digest, timeout and review-required metadata.

The same-origin public Caddy route already proxies `/api/*` to the NEEL app.
The gateway endpoints are therefore reachable over HTTPS without exposing the
Worker container or its queue volume. The Worker remains on
`network_mode: none`.

## Server-side configuration

Set the following in the NEEL host's private `.env`:

- `NEEL_SANDBOX_GATEWAY_TOKEN`: a unique random secret of at least 32 bytes.
- `NEEL_SANDBOX_GATEWAY_WAIT_SECONDS=22`.

Set these server-side Floot project secrets:

- `NEEL_SANDBOX_URL=https://<NEEL_DOMAIN>` (origin only, no path).
- `NEEL_SANDBOX_GATEWAY_TOKEN`: exactly the same secret as on the NEEL host.

Never put the token in page code, browser storage, a URL, logs or source control.
The Floot secret must be provisioned through its secure resource/secret flow;
the owner must connect it. Do not paste the secret into chat.

## Health semantics

`GET /api/v1/sandbox/health` confirms the token and shared queue are reachable.
It does not claim that the Worker process is alive. Worker liveness is confirmed
only when an execution task is claimed and completed. If Bubblewrap is missing
or unavailable, the task fails closed with `sandbox_unavailable`.

## Limits and safety

- Source: 32 KiB maximum.
- Worker wall-clock timeout: 15 seconds; gateway wait: 22 seconds.
- Worker process runs in a private Bubblewrap namespace without network access.
- Floot stores only a SHA-256 digest and bounded stdout/stderr, not submitted
  source code.
- The gateway uses a dedicated queue owner and one attempt per execution.
- The gateway rejects new work above 10 tasks per rolling minute or 2 active tasks for its dedicated owner.
- No repository write, patch application, commit, deployment or self-edit is
  exposed by this endpoint.
- All engineering outputs remain advisory and require qualified review.

## Deployment acceptance

1. Configure matching server-only token values on NEEL and Floot.
2. Deploy the NEEL app and Worker from the same accepted code revision.
3. Verify `/api/v1/sandbox/health` returns the gateway identity.
4. Run `print(6 * 7)` from the authenticated Floot Sandbox page.
5. Verify stdout is `42`, the queue task completed, and the Floot history
   stores only the digest and bounded result.
6. Verify wrong tokens receive 401, oversized input receives 413, and stopping
   Bubblewrap produces 503 without falling back to host Python.
7. Run the real Bubblewrap namespace integration test on the deployment host.
   Do not enable untrusted code execution until it passes.

This is a staged integration branch. It is not merged or deployed by this work.
