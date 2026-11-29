# Qdrant — NEEL evaluation record

- Upstream: https://github.com/qdrant/qdrant
- Pinned commit: `23065a0bf6857c3e5da45f6c8939cc746cc0580e`
- License reviewed: Apache License 2.0 (retain LICENSE and applicable notices)
- Upstream default branch: `master`
- Repository size reported by GitHub: 78166 KB (approximate GitHub repository-size metric)
- Upstream README describes Qdrant as a vector similarity search engine/database storing vectors with payloads and supporting filtering and semantic search.
- Implementation language: Rust; client libraries include Python and JavaScript/TypeScript.
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: semantic/vector retrieval for NEEL's knowledge base, engineering documents, project memory, and retrieval-augmented generation.
- NEEL decision: evaluation only. Qdrant is a server/database, not a turnkey memory system; NEEL still needs an embedding strategy, Persian retrieval evaluation, schema, retention/deletion policy, and a client adapter.
- Status: pinned only; not installed, executed, or connected to NEEL Core.
- Resource/offline note: self-hosting is possible, but it requires a compatible server/runtime and persistent storage; this is not a lightweight Android-native component. Local deployment may be considered later on a suitable host. Cloud service is not required and must not be enabled by default.
- Security note: upstream README warns that a basic container launch is unauthenticated and exposed on all interfaces. Never expose a Qdrant instance publicly without authentication, network restrictions, and reviewed access controls. Do not start a service as part of this import.
- Safety boundary: any future adapter must preserve NEEL's owner-approval gate, workspace-path restrictions, event logging, and access controls; no public bind or external telemetry by default.
- Next checks: benchmark Persian and mixed-language engineering retrieval, select local embedding model, design collections and access isolation, review backups/deletion, and run integration tests on a suitable host.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/qdrant`
