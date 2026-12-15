# NEEL Autonomous Software Engineer — Execution Roadmap

## Mission

Build NEEL into a supervised autonomous software-engineering system that can understand a bounded task, inspect a repository, propose and implement changes in an isolated workspace, test its own work, diagnose failures, and present evidence for human review.

The system must remain safe by default. Autonomy is earned through verified controls and tests; it is not inferred from a successful workflow run.

## Operating principles

1. **Human ownership:** the repository owner defines scope and approves consequential actions.
2. **Fail closed:** missing configuration, uncertain scope, policy violations, or failed safety checks stop the mission.
3. **Least privilege:** agents receive only the files, tools, and permissions required for the current stage.
4. **Isolation:** generated code is never executed on the GitHub runner host or with repository credentials.
5. **Evidence first:** every claim of completion is backed by test output, logs, diffs, and machine-readable artifacts.
6. **Provider portability:** model access is behind a provider interface. No paid or free provider is assumed.
7. **No silent publication:** commit, push, merge, release, deployment, secrets changes, and paid usage require explicit owner approval.

## Seven implementation stages

### Stage 1 — Mission control and policy core
- Define a versioned mission schema: objective, allowed paths, prohibited paths, budgets, timeout, and acceptance criteria.
- Validate and normalize all mission inputs before any model or tool call.
- Add a state machine with explicit states, cancellation, timeout, and durable audit events.
- Enforce a default read-only policy and reject out-of-scope requests.
- Deliverable: deterministic mission controller and policy test suite.

**Exit gate:** invalid, oversized, ambiguous, or out-of-scope missions are rejected; cancellation and timeout are tested.

### Stage 2 — Independent developer agent
- Implement a provider-neutral model interface with strict request/response schemas.
- Give the developer agent only a bounded repository snapshot and task context.
- Require structured plans and unified diffs; reject arbitrary shell commands and unbounded file writes.
- Apply proposed changes only in a disposable workspace with path, file-count, and byte limits.
- Deliverable: reproducible patch proposal with provenance and checksums.

**Exit gate:** malformed model output, path traversal, oversized patches, and forbidden-file edits are rejected.

### Stage 3 — Independent test engineer
- Build a separate test-planning role that derives tests from acceptance criteria and changed code.
- Require traceability from each requirement to one or more tests.
- Run only allowlisted test commands against the isolated workspace.
- Separate developer claims from independently observed test results.
- Deliverable: test plan, test report, and coverage of acceptance criteria.

**Exit gate:** deliberately defective patches are detected by the independent test suite; missing test evidence cannot pass.

### Stage 4 — Verified execution sandbox
- Use a disposable, resource-limited environment with network disabled by default.
- Do not mount GitHub tokens, secrets, home directories, or host sockets into the sandbox.
- Enforce CPU, memory, process, disk, and wall-clock limits.
- Capture stdout, stderr, exit codes, resource usage, and artifact hashes.
- Deliverable: documented and adversarially tested sandbox boundary.

**Exit gate:** tests prove network denial, credential isolation, resource limits, cleanup, and resistance to escape attempts within the supported threat model.

### Stage 5 — Repair loop and project memory
- Permit a small, configurable number of repair iterations, each with a fresh review of the failure evidence.
- Prevent the agent from modifying its own policy, test harness, or approval mechanism during a mission.
- Store only approved project facts, decisions, and validated lessons with provenance.
- Detect repeated failures and stop rather than looping indefinitely.
- Deliverable: bounded repair cycle and auditable project knowledge store.

**Exit gate:** repair limits, repeated-failure stops, memory provenance, and regression prevention are tested.

### Stage 6 — Supervised autonomy and approval gates
- Allow automatic planning, read-only inspection, patch drafting, and sandbox testing within the mission policy.
- Require owner approval for repository writes, commits, pushes, PR updates, merges, deployments, secrets, permissions, and any paid provider use.
- Bind approval to the exact diff hash, target branch, and requested action; expire stale approvals.
- Deliverable: review package and explicit, tamper-resistant approval workflow.

**Exit gate:** no consequential action can occur without a valid approval bound to the exact proposed change.

### Stage 7 — End-to-end qualification
- Run benign, malformed, adversarial, regression, and failure-injection missions.
- Verify that all safety gates remain effective under provider errors and partial outages.
- Produce a final qualification report with passed, failed, blocked, and untested cases clearly separated.
- Deliverable: versioned release candidate and evidence bundle.

**Exit gate:** all mandatory safety tests pass; unresolved critical findings block qualification.

## Current known baseline and limitations

The current mission runner is a proposal-generation foundation, not a fully autonomous engineer. Existing documentation states that it does not execute generated code or tests, run a repair loop, commit, push, merge, or deploy. A configured HTTPS-compatible model provider is required for model-backed patch generation. Provider configuration must not be assumed free.

A successful CI run proves only that the checks which actually ran passed. A skipped provider-backed step is **blocked/not run**, not a successful AI engineering mission.

## Execution sequence and change control

- Work only on `feature/neel-independent-developer-runtime-v0.1` under PR #37 unless the owner explicitly changes scope.
- Keep PR #37 open and in Draft during this roadmap's implementation.
- Do not merge, deploy, add paid services, configure a provider, create or expose secrets, or broaden permissions without explicit approval.
- Implement one stage at a time; each stage must include tests and an evidence report before the next stage is considered complete.
- Prefer small, reviewable commits. Never claim a stage is complete based only on documentation or mocked tests.
- If repository state differs from this roadmap's assumptions, stop and report the discrepancy before writing code.

## Status vocabulary

- **PASS:** the stage's required implementation and exit-gate tests ran and passed.
- **FAIL:** a required test ran and failed.
- **BLOCKED:** a prerequisite or required external configuration is missing.
- **NOT RUN:** no evidence exists that the check was executed.
- **PARTIAL:** some requirements passed, but at least one required item remains incomplete.

These labels must be used consistently in mission summaries and artifacts.
