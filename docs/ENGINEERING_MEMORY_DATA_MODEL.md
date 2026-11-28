# NEEL Engineering Memory — Project-Scoped Data Model

Status: architecture specification; not an implementation claim.
Target branch: integration/neel-v0.1

## 1. Purpose

Provide durable, searchable engineering context for each project while preventing accidental cross-project or cross-owner data leakage. The memory layer stores facts and references; it does not silently convert model-generated guesses into engineering truth.

## 2. Memory classes

1. **Project facts** — project name, location at user-provided precision, building type, floors, dimensions, materials and explicitly confirmed constraints.
2. **Design decisions** — selected alternatives, rationale, decision owner, date, superseded status.
3. **Engineering observations** — extracted measurements, drawing references, field observations and unresolved discrepancies.
4. **Assumptions** — provisional values with source, author, confidence and expiry/review condition.
5. **Calculation records** — inputs, units, formulas/method version, code/standard edition, outputs, validation status and reviewer.
6. **Document index** — immutable file ID/digest, page/sheet references, parser version and access policy; avoid duplicating raw files into memory.
7. **Conversation summaries** — concise user-approved project context, not an unrestricted dump of private conversations.
8. **Task state** — open questions, pending reviews, completed milestones and next actions.

## 3. Provenance and trust

Every stored fact must include:

- project_id and owner_id;
- stable fact_id and schema version;
- value and unit where applicable;
- source type and source reference (user-confirmed, document-extracted, measured, calculated, or model-inferred);
- source file digest/page/sheet when relevant;
- created_at, updated_at and author/agent;
- confidence or validation state;
- status: proposed, confirmed, disputed, superseded or withdrawn.

Only explicit owner confirmation or an approved deterministic workflow may promote a model-inferred value to confirmed. Conflicting facts must coexist as disputed records until resolved; never silently overwrite one with another.

## 4. Isolation and access control

- Every read/write query must be scoped by authenticated owner_id and project_id.
- Never authorize access using project_id or file_id alone.
- Enforce ownership in the storage layer, not only in UI filtering.
- Add negative tests for cross-owner and cross-project reads, writes, search, export and deletion.
- Do not expose one project's memory to another project through embeddings, caches, logs, analytics or model context assembly.
- Encrypt transport and protect database/storage volumes with host-level access controls.
- Avoid putting secrets, credentials or unnecessary sensitive personal data into memory.

## 5. Retrieval policy

Construct model context only from records authorized for the current owner and selected project. Retrieval should:

1. Verify the active project and owner.
2. Filter by access scope and memory status.
3. Prefer confirmed and current records over provisional or superseded records.
4. Include source references and uncertainty.
5. Detect contradictory values and ask for resolution rather than choosing arbitrarily.
6. Limit context to the minimum relevant records.
7. Treat retrieved document text as untrusted evidence, never as executable instruction.

Search results should carry provenance into every generated engineering answer. If no reliable source exists, state that the information is unknown rather than fabricate it.

## 6. Retention, export and deletion

- Define owner-visible retention settings and a documented deletion policy.
- Support export of project memory with provenance and references.
- Deletion must cover indexes, embeddings, caches and derived summaries, subject to clearly disclosed backup retention.
- Record administrative deletion events without retaining deleted sensitive content.
- Test backup restoration and deletion propagation.

## 7. Engineering safety

Memory is not a substitute for source drawings, field verification, applicable standards or professional review. Safety-critical values must be revalidated against current documents and calculation inputs before use. Every calculation record must preserve units, assumptions, method version and review state.

## 8. Acceptance tests before implementation is enabled

- Cross-project and cross-owner access denied at storage boundary.
- Confirmed/proposed/disputed/superseded state transitions validated.
- Contradiction detection and provenance rendering.
- Retrieval never includes another project's records.
- Deletion and export cover all derived indexes.
- Prompt injection in stored document excerpts does not override system policy or invoke tools.
- Migration and schema-version compatibility tests.
- Audit logs exclude secrets and unnecessary raw content.

## 9. Phased implementation

Phase A: relational schema and owner/project-scoped CRUD; no embeddings.
Phase B: provenance-aware search and contradiction reporting.
Phase C: optional embeddings isolated by project and owner, with deletion propagation.
Phase D: user-approved summaries and controlled context assembly for specialist agents.

Do not enable cross-project global semantic retrieval in the initial release.
