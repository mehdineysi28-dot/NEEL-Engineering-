# Hugging Face smolagents — NEEL evaluation record

- Upstream: https://github.com/huggingface/smolagents
- Pinned commit: `474bb3314bb6b6e18d8a743f5f6582c06dd3b6e2`
- License reviewed: Apache License 2.0 (retain LICENSE, copyright notices, and required notices on redistribution)
- Upstream default branch: `main`
- Repository size reported by GitHub: 7515 KB (approximate GitHub repository-size metric)
- Python requirement declared by upstream `pyproject.toml`: `>=3.10`
- Declared core dependencies include huggingface-hub, requests, rich, jinja2, pillow, and python-dotenv. Optional extras include Docker, MCP, audio, vision, transformers, LiteLLM, and provider integrations.
- Import method: Git submodule; upstream source remains in its own repository.
- Candidate purpose: lightweight, model-agnostic agents, code-based tool use, and support for text/vision/audio inputs; README documents local Transformers and Ollama model options.
- NEEL decision: evaluation only. Its CodeAgent can execute generated Python; do not enable code execution until a NEEL-controlled isolated sandbox is configured and adversarially tested. Never treat a framework's optional sandbox integrations as proof of NEEL sandbox safety.
- Status: pinned only; not installed, executed, or connected to NEEL Core.
- Privacy/offline note: optional telemetry and hosted/provider integrations must remain disabled unless explicitly reviewed and approved. Local model support does not guarantee every feature works fully offline.
- Safety boundary: any future adapter must preserve NEEL's owner-approval gate, workspace-path restrictions, event logging, and isolated worker boundary; prohibit unrestricted host filesystem, shell, network, and credential access.
- Next checks: review exact dependency lock/compatibility, tool permissions, sandbox backend requirements, local model support, and offline behavior; write adapter contract and tests before activation.

To fetch the pinned source in a local clone:
`git submodule update --init --recursive third_party/smolagents`
