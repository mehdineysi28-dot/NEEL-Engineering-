# NEEL Specialist Agents — Registry and Safety Contract

Status: architecture specification; specialist agents are not claimed to be implemented or professionally validated.
Target branch: integration/neel-v0.1

## 1. Initial specialist roles

- Civil Engineering Tutor: explains concepts, terminology, drawings and learning exercises.
- Drawing Reader: indexes sheets, symbols, dimensions, notes and cross-references with page/sheet citations.
- Structural Assistant: helps organize structural inputs, load paths, preliminary checks and questions for review.
- Foundation Assistant: explains soil/foundation documents, extracts geotechnical parameters and flags missing evidence.
- Architecture Assistant: supports room schedules, spatial requirements, drawing coordination and code-check preparation.
- MEP Coordinator: identifies visible service routes, equipment schedules and coordination conflicts.
- Quantity Surveying Assistant: extracts measurable items, units, quantities and source references for takeoff review.
- Construction Planner: organizes work packages, dependencies, risks, procurement and progress reporting.

These are assistant roles, not licensed professionals or autonomous authorities.

## 2. Common agent manifest

Each agent must declare:

- stable agent_id and semantic version;
- display name and supported Persian/English labels;
- domain and explicit scope;
- supported input types and schema versions;
- output schema and required provenance fields;
- allowed tools (default empty);
- forbidden actions;
- risk tier and approval requirements;
- deterministic validators and test suite;
- model/provider requirements, if any;
- data access scope (current owner and selected project only);
- maintainer, license and dependency inventory for external components.

Reject manifests with unknown tools, unbounded permissions, missing version or missing safety policy.

## 3. Task lifecycle

`received` → `validated` → `context_authorized` → `planned` → `awaiting_approval` (when required) → `running` → `validated_output` → `completed`

Failure states: `rejected`, `cancelled`, `timed_out`, `failed`, `needs_human_review`.

The orchestrator owns lifecycle transitions. An agent cannot self-approve, change its permissions, select another owner/project, or bypass a failed validator.

## 4. Risk and tool policy

- Tier 0: explanation and read-only summarization; no external side effects.
- Tier 1: extraction, classification and draft calculations; outputs clearly labeled preliminary.
- Tier 2: writes to project memory, generated files, or external provider transmission; explicit owner approval and audit event required.
- Tier 3: code execution, deployment, deletion, financial action, structural design approval, or physical-control action; prohibited by default or requires a separate explicitly authorized workflow and qualified human review.

All tools are deny-by-default and bound to JSON schemas, per-task budgets, timeouts and allowlisted paths. Prompt content, uploaded drawings and retrieved memories cannot grant tool permissions.

## 5. Engineering output contract

For every substantive engineering result, return:

- concise conclusion;
- source documents and exact page/sheet/detail references;
- extracted facts separately from assumptions and model inferences;
- units and coordinate/reference conventions;
- method, formula or applicable standard edition where relevant;
- missing inputs and uncertainty;
- validation status;
- whether qualified professional review is required.

A numerical result without units, assumptions and traceable inputs is invalid. The agent must not invent dimensions, material grades, loads, soil properties, code clauses or drawing details.

## 6. Structural and safety-critical boundaries

The Structural Assistant and Foundation Assistant may explain, extract, organize and perform approved preliminary calculations using validated deterministic modules. They must not certify a design, issue construction-ready reinforcement details, or claim code compliance without a separately validated workflow and qualified engineer approval.

If drawings conflict, soil data is missing, load combinations are unclear, units are ambiguous, or the governing code edition is unknown, the result must be marked incomplete and request review rather than guess.

## 7. Orchestrator controls

- Authenticate owner and selected project before assembling context.
- Apply project-scoped memory retrieval and document authorization.
- Pass only the minimum required context to an agent.
- Keep agent outputs untrusted until schema and domain validators pass.
- Require explicit approval for external transmission and all side effects.
- Record agent/version, prompt-template version, tool calls, input references, approvals and validation outcomes.
- Enforce cancellation, timeout, token/cost budgets and bounded retries.
- Prevent agent-to-agent permission escalation and circular delegation.

## 8. Testing requirements

- Manifest validation and unknown-tool rejection.
- Cross-owner/project access denial.
- Prompt injection in drawings, documents and memory.
- Hallucinated dimension/material/load and unit confusion tests.
- Contradictory drawing and stale-memory scenarios.
- Missing geotechnical inputs and unknown code-edition scenarios.
- Tool allowlist, path traversal, approval bypass and replay attempts.
- Deterministic calculation regression tests with reference cases.
- Output schema, provenance and uncertainty enforcement.
- Timeout, cancellation, retry and budget exhaustion.

## 9. Open-source component intake

For every external agent, parser, OCR engine, library or model integration, record repository URL, exact version/commit, license compatibility, maintenance activity, dependency tree, known vulnerabilities, network behavior, data handling, sandbox needs and integration tests. Pin dependencies and review changes before upgrades. Do not execute an untrusted repository's setup scripts or agent code on the host.

## 10. Delivery sequence

1. Implement registry and manifest validation only.
2. Add read-only tutor and drawing-indexer workflows.
3. Add deterministic calculation tools behind typed interfaces and regression tests.
4. Add project-scoped memory retrieval.
5. Add specialist orchestration with budgets and audit.
6. Enable write/external side effects only after explicit approval and security review.
