# NEEL Open-Source Toolkit — Integration Registry

This branch is an isolated staging area for evaluating third-party open-source projects for NEEL.
It does **not** copy, install, execute, or activate any third-party code yet.

## Integration rules

1. Keep NEEL Core, Bridge, memory contracts, security controls, and existing PWA/ORBITAL work authoritative.
2. Prefer adapters and isolated modules over replacing existing NEEL components.
3. Do not run third-party agents with access to the host filesystem, credentials, production services, or the primary NEEL workspace.
4. Pin every imported dependency to an immutable commit before importing it.
5. Review each repository's current license, notices, dependencies, maintenance status, platform support, and security posture before vendoring.
6. Third-party source must live in isolated directories under `third_party/`; integration adapters belong under `src/neel_integrations/`.
7. No API keys, paid providers, deployment, merge, or production activation without owner approval.
8. Civil/structural outputs are advisory until independently validated by qualified engineering review.

## Candidate projects

| Capability | Repository | Candidate use | Initial disposition |
|---|---|---|---|
| Coding agent | https://github.com/OpenHands/software-agent-sdk | Isolated coding-agent adapter | Evaluate in sandbox first |
| Coding agent platform | https://github.com/OpenHands/OpenHands | Optional agent runtime reference | Evaluate overlap and resource needs |
| Stateful agent orchestration | https://github.com/langchain-ai/langgraph | Workflow/state orchestration adapter | Compare with current NEEL orchestrator |
| Multi-agent framework | https://github.com/crewAIInc/crewAI | Specialist-agent coordination | Evaluate; do not duplicate NEEL roles blindly |
| Lightweight agents | https://github.com/huggingface/smolagents | Small tool-using agent option | Evaluate |
| Vector database | https://github.com/qdrant/qdrant | Retrieval/memory backend option | Compare with existing storage and offline needs |
| Knowledge/RAG framework | https://github.com/run-llama/llama_index | Document retrieval adapter | Evaluate |
| Document parsing | https://github.com/docling-project/docling | PDF/document structure extraction | Evaluate CPU/RAM and Persian support |
| OCR/document AI | https://github.com/PaddlePaddle/PaddleOCR | Image/PDF OCR | Test Persian/Arabic scripts before selection |
| Speech recognition | https://github.com/openai/whisper | Speech-to-text | Test Persian accuracy and runtime cost |
| Speech recognition runtime | https://github.com/ggml-org/whisper.cpp | Lower-resource Whisper inference | Evaluate Android/server builds |
| Speech toolkit | https://github.com/k2-fsa/sherpa-onnx | On-device/offline audio pipeline | Verify Persian models |
| Text-to-speech | https://github.com/rhasspy/piper | Local speech output | Verify Persian voice/model availability |
| Browser automation | https://github.com/browser-use/browser-use | Browser task adapter | Restrict domains and permissions |
| Browser automation | https://github.com/microsoft/playwright | Deterministic browser automation | Use inside isolated worker |
| Mobile app shell | https://github.com/ionic-team/capacitor | Package NEEL ORBITAL as Android app | Preferred mobile packaging candidate |
| Local model runtime | https://github.com/ggml-org/llama.cpp | Local model inference | Hardware/model compatibility evaluation |
| Model runtime | https://github.com/microsoft/onnxruntime | ONNX inference backend | Evaluate Android and server support |
| CAD/modeling | https://github.com/FreeCAD/FreeCAD | CAD/3D model workflow | Separate desktop engineering worker |
| BIM/IFC | https://github.com/IfcOpenShell/IfcOpenShell | IFC parsing and BIM interoperability | Evaluate |
| Structural analysis | https://github.com/OpenSees/OpenSees | Structural analysis adapter | Requires engineering validation |
| Finite element analysis | https://github.com/Dhondtguido/CalculiX | FEA solver option | Verify source/license/build and validation |
| GIS | https://github.com/qgis/QGIS | Geospatial analysis | Desktop/server workload, not Android core |
| Workflow automation | https://github.com/n8n-io/n8n | Optional external workflow engine | Check license and avoid duplicating core queue |
| Durable workflows | https://github.com/temporalio/temporal | Long-running task orchestration | Heavy server dependency; compare first |
| Observability | https://github.com/langfuse/langfuse | Trace/evaluation dashboard | Optional; assess data privacy |
| Secure isolation | https://github.com/google/gvisor | Container isolation layer | Infrastructure-specific evaluation |
| MicroVM isolation | https://github.com/firecracker-microvm/firecracker | Stronger worker isolation | Requires compatible Linux host/kernel |

## Required review record per project

- Exact upstream commit SHA and release/tag
- License and required notices
- Last release/activity and known security advisories
- Runtime, dependencies, RAM/CPU/storage requirements
- Android compatibility and offline capability
- Persian language/model availability
- Existing NEEL component overlap
- Adapter design and permissions
- Test plan, rollback plan, and owner approval

## Import status

Candidate entries remain subject to individual review. Five projects are now pinned as Git submodules for evaluation: OpenHands Software Agent SDK (MIT), LangGraph (MIT), CrewAI (MIT), Hugging Face smolagents (Apache-2.0), and Qdrant (Apache-2.0). Their upstream source is not vendored into NEEL Git objects, and none has been installed, executed, configured, or activated. See `docs/third_party/` for exact pinned commits and review notes. Continue with one project at a time; do not activate any tool before adapter tests and owner approval.
