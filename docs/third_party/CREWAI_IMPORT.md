# CrewAI — NEEL evaluation record

- Upstream: https://github.com/crewAIInc/crewAI
- Pinned commit: `9c6aeb80f9a81d57f17e503e2b9707403c6f6121`
- License reviewed: MIT (upstream LICENSE fetched; retain copyright and license notice)
- Upstream default branch: `main`
- Repository size reported by GitHub: 309735 KB (approximate GitHub repository-size metric; not a precise checkout size)
- Python requirement declared by upstream `pyproject.toml`: `>=3.10,<3.14`
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: high-level role-based multi-agent collaboration (Crews) and event-driven workflows (Flows).
- NEEL decision: evaluation only. Potentially useful for composing specialist agents, but overlaps with NEEL's own task orchestration and LangGraph's workflow capabilities. Do not introduce a second competing orchestrator without a comparison and adapter design.
- Status: pinned only; not installed, executed, or connected to NEEL Core.
- Privacy note: upstream README describes optional tracing/observability and commercial AMP services. Do not enable tracing, cloud control-plane features, telemetry, or any external service by default. Review data flows and consent before any future use.
- Safety boundary: any future adapter must preserve NEEL's owner-approval gate, workspace-path restrictions, event logging, and isolated worker boundary. No credentials or unrestricted host access.
- Next checks: inspect runtime dependencies and tool integrations, compare Crews/Flows against NEEL Core and LangGraph, verify local/offline model support and resource use, then write adapter contract and tests before activation.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/crewai`
