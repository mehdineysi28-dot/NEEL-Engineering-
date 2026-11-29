# LangGraph — NEEL evaluation record

- Upstream: https://github.com/langchain-ai/langgraph
- Pinned commit: `3e3dbd42c5329dd404669ccd923c005c814bee3a`
- License reviewed: MIT (upstream LICENSE fetched from repository default branch)
- Upstream default branch: `main`
- Repository size reported by GitHub: 533814 KB (approximate GitHub repository-size metric; not a precise checkout size)
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: durable, stateful workflow/agent orchestration with human-in-the-loop checkpoints.
- NEEL decision: evaluation only. NEEL already has its own task/approval/runtime concepts, so LangGraph must not replace the NEEL orchestrator without a measured gap and explicit design review.
- Status: pinned only; not installed, executed, or connected to NEEL Core.
- Safety boundary: any future adapter must preserve NEEL's approval gate, workspace-path restrictions, event logging, and isolated worker boundary. No credentials or unrestricted host access.
- Next checks: inspect Python package requirements, persistence/checkpoint dependencies, compatibility with NEEL's current task model, resource costs, and offline behavior; write adapter contract and tests before activation.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/langgraph`
