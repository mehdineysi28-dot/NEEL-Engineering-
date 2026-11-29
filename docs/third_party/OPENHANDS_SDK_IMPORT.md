# OpenHands Software Agent SDK — NEEL evaluation

- Upstream: https://github.com/OpenHands/software-agent-sdk
- Pinned commit: `f57204b8af4e881de493d813cb6a389ab9609e57`
- License reviewed: MIT (upstream LICENSE at the pinned commit)
- Import method: Git submodule (source remains in upstream repository; not vendored into NEEL Git objects)
- Purpose: candidate coding-agent SDK for a future isolated NEEL developer worker.
- Status: registered and pinned for evaluation only. Not installed, executed, configured with a model/provider, or connected to NEEL Core.
- Safety: do not grant host filesystem, secrets, production, or unrestricted network access. Any execution must use an isolated disposable workspace and explicit capability allowlists.
- Resource note: upstream repository reports a substantial repository size; submodule avoids duplicating its full history/source in NEEL.
- Next checks: inspect package manifests and transitive dependencies; verify Python/TypeScript support needed by NEEL; design a narrow adapter; add tests before activation.

The submodule pointer pins the exact upstream commit. To fetch its source in a local clone, run:
`git submodule update --init --recursive third_party/openhands-software-agent-sdk`
