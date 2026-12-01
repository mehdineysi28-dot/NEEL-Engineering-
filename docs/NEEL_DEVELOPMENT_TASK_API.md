# NEEL Development Task API

The integrated application mounts `NEELDevelopmentTaskAPI` at
`/api/v1/development/tasks`, using the existing Chat API session authority,
the persistent `DevelopmentTaskStore`, and the same durable
`PersistentTaskQueue` already used by the Worker. It does not create a
second queue.

## Routes

- `POST /api/v1/development/tasks`: create a planned task using JSON
  `task_id`, `request`, and optional `project_id`. Optional
  `Idempotency-Key` is scoped to the authenticated owner. When the Worker
  manager is wired, the task is admitted to the shared queue and returns
  `202 Accepted` plus queue state.
- `GET /api/v1/development/tasks`: bounded owner-scoped list; optional
  `limit` (1-100) and `project_id` query parameters.
- `GET /api/v1/development/tasks/{task_id}`: owner-scoped task and queue status.
- `GET /api/v1/development/tasks/{task_id}/events?after_sequence=0&limit=100`:
  bounded owner-scoped audit pagination.
- `POST /api/v1/development/tasks/{task_id}/cancel`: owner-scoped cooperative
  queue cancellation. Cancellation fences off the previous worker lease and
  appends a revisioned `worker_queue_cancelled` event to the development audit
  history. The queue remains authoritative for execution state; the domain
  lifecycle stage is not rewritten because it has no `cancelled` stage.
- `POST /api/v1/development/tasks/{task_id}/decision`: owner-only review
  decision with JSON `approved` (boolean), optional `note` (up to 1000
  characters), and required `expected_revision`. Stale revisions return
  conflict; the decision is audited and never applies a patch or grants
  execution, Git, merge, or deploy capabilities.

## Security and capability boundary

The adapter reuses the Chat API session, requires same-origin plus CSRF for
POST, and never accepts owner identity from the client. Cross-owner reads are
reported as not found. Queue admission uses the existing per-owner rate and
active-task limits, bounded retries, lease ownership, and fencing tokens.

The API does **not** expose patch application, arbitrary command execution,
Git writes, merge, or deploy. The registered Worker operation currently
produces a deterministic read-only plan; it does not inspect repository
contents or call a model. Owner approval is not treated as an execution grant.
The API reports that code execution and patch application remain disabled.

The Worker planning response now includes a deterministic `workstream`
classification (`tests`, `security`, `api`, `worker`, `pwa`, `docs`,
`integration`, or `general`) and a small set of workstream-specific
acceptance criteria. This is explicit keyword routing, not model reasoning or
repository inspection. Plans also state that patch attempts are disabled and
tests remain blocked until a verified sandbox is available. These fields help
make queued requests reviewable without expanding execution privileges.

## Remaining work

Artifact bytes and verified workspace paths are not yet part of this flow.
The development lifecycle store is still a separate domain/audit record rather
than the authoritative Worker state machine; the queue is authoritative for
execution status. A later phase must reconcile those transitions transactionally
or via an idempotent outbox before claiming unified recovery semantics.
The PWA team page now submits, lists, refreshes, and cancels missions through this API after authenticated login. The UI shows both the domain lifecycle stage and queue state; it does not claim that a completed planning job has generated or executed a patch. Real-host sandbox proof,
provider configuration, model-backed repository inspection, patch generation,
repair loops, and GitHub diff artifacts remain blocked or unimplemented.
