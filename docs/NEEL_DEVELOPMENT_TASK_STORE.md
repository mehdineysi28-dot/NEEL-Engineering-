# NEEL Development Task Store

## Scope

`src/neel_core/development_store.py` adds SQLite persistence for the existing
`DevelopmentTask` lifecycle contract. It is a persistence adapter, not an
autonomous code executor or patch applier.

## Guarantees implemented

- SQLite schema for tasks, ordered evidence metadata, lifecycle events and
  owner-scoped idempotency keys.
- `BEGIN IMMEDIATE` around creation and state transitions so load/validate/
  write operations are serialized.
- Optimistic revision checks; stale worker updates fail with
  `DevelopmentTaskConflict` and do not mutate the task.
- Owner-scoped reads, lists and event retrieval. A task owned by another user
  is reported as not found.
- Ordered artifact metadata is revalidated against the domain model when
  loaded from storage.
- Every successful create/transition appends a sequenced event in the same
  transaction as the state update.
- Bounded list sizes and strict idempotency/failure reason formats.
- Database paths reject existing and dangling symbolic links and non-regular file targets.
- Audit event reads support owner-scoped pagination with validated cursor and page-size bounds.

## Deliberate limitations

- The database path must be placed in a private, persistent application data
  directory by the eventual runtime adapter. This class does not choose a
  deployment path or configure filesystem permissions for a service account.
- This is not yet wired to HTTP API, Worker queue, PWA, or authenticated
  session identity. Callers must pass the authenticated owner's stable ID;
  never accept owner IDs supplied directly by an untrusted client.
- SQLite durability does not implement distributed leases, cross-host
  coordination, automatic checkpoint recovery, retention, or backup policy.
- Artifact rows store metadata only; artifact bytes remain in a separately
  guarded workspace.
- Owner approval records a decision only. It does not apply patches, write Git,
  commit, push, merge, or deploy.
- No generated code is executed by this store.

## Validation

The focused tests in `tests/test_development_store.py` cover database reopen,
idempotent creation, payload mismatch, stale revisions, owner isolation,
project filtering, event sequencing and pagination, unsafe database path rejection, owner decision,
terminal failure and the absence of patch/Git capabilities. The full existing Python test suite remains
the CI gate; actual test results must be read from the matching GitHub Actions
run for the commit under review.


## Runtime progress checkpoints

The store now exposes `record_progress` for three explicit event types:
`repair_attempt_completed`, `mission_checkpoint`, and
`mission_recovery_blocked`. Each checkpoint is owner-scoped, revision-checked,
transactional, JSON-validated, and bounded to 8 KiB. It increments the task
revision and appends the audit event atomically without pretending that the
domain lifecycle has advanced to PATCHED or TESTED.

`IndependentDeveloper.run_mission_with_repair_persisted` can use this API to
record each completed attempt. It stores bounded status, changed paths and a
SHA-256 of captured execution evidence rather than copying stdout/stderr into
the audit database. A provider-unavailable condition is recorded as
`mission_recovery_blocked`; no executor call is made. The method is an
explicit library entry point, not yet enabled as a production Worker handler
or automatically wired into the authenticated HTTP API. The actual sandbox
host must still pass preflight before an execution adapter is constructed.


## Worker/API integration and restart recovery

The authenticated application and Worker now share the same
`development.sqlite3` lifecycle database under the guarded state directory.
The existing queue claim carries the persisted owner and project identifiers
into `WorkerContext`; handlers must not infer ownership from request text.
The Worker service registers the pickle-safe
`PersistedDevelopmentPlanHandler` for the existing `development_plan`
operation. It checks the queue envelope against the owner-scoped domain record
before writing a checkpoint.

This handler deliberately performs deterministic, read-only planning only.
It does not instantiate a model provider, inspect a checkout, generate a
patch, invoke a sandbox, or change Git. The plan is recorded as a
`mission_checkpoint` event in the same store used by the API.

Checkpoint writes accept an optional per-task idempotency key. The read-only
plan uses `read-only-plan-v1`; a retry after a Worker process exits between
checkpoint persistence and queue completion returns the existing checkpoint
instead of appending a duplicate. The queue's existing lease expiry and
fencing-token reclaim mechanism supplies at-least-once redelivery. A stale
worker still cannot complete the queue item because queue completion checks
the current fencing token.

This is restart-safe recovery of the deterministic planning/checkpoint step,
not a resumable model-driven patch/test/repair mission. Provider-backed
generation, isolated patch execution, artifact materialization, and full
mission-stage recovery remain disabled until separately implemented and
verified. Owner approval, Git write, merge, and deployment remain separate
capabilities and are not enabled by this integration.


## Immutable mission artifacts and checkpoint restoration

The Worker uses a private `development-artifacts` directory under the guarded
state root. `MissionArtifactStore` writes bounded (maximum 2 MiB per artifact)
content-addressed blobs through `WorkspaceGuard` descriptor-safe operations.
Artifact references contain only a logical name, relative path, SHA-256 digest,
and byte length; readers verify path identity, regular-file type, exact length,
and digest before returning content. The store does not extract archives or
execute artifact contents.

The deterministic read-only plan is serialized canonically, persisted as an
immutable `read_only_plan` artifact, and then referenced by an owner-scoped
`mission_checkpoint` event. On a Worker retry, the handler looks up the
checkpoint, verifies and restores the referenced artifact, validates its
schema and task request, and returns it without creating a duplicate event.
A crash after blob creation but before the database checkpoint may leave an
unreferenced content-addressed blob; this is harmless and can be garbage
collected later under a separate, carefully scoped retention policy.

This is verified recovery for the deterministic planning artifact only. It is
not yet a resumable source checkout, generated patch, test-run, or repair-cycle
artifact pipeline. Those stages remain disabled; no Provider is invoked and
no repository file, Git ref, commit, merge, or deployment is changed.
