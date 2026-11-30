# NEEL ↔ LangGraph adapter v0.1

## What is connected

The adapter at `src/neel_integrations/langgraph/` uses NEEL's existing
`TaskOrchestrator` and specialist registry as the source of truth. It translates
the resulting specialist steps and dependencies into a serializable,
LangGraph-shaped graph plan.

This creates a stable integration boundary without replacing NEEL's queue,
worker, security, approval, or audit components.

## Deliberate limits

- The third-party LangGraph package is not imported.
- No LangGraph StateGraph is instantiated or compiled.
- No node function is registered or invoked.
- No model/provider, tools, network, filesystem, or generated code is used.
- Plans are metadata only; `execution_enabled`, `provider_enabled`, and
  `tools_enabled` are always false.
- NEEL's current deterministic orchestrator remains authoritative.

## Why this stage

A live LangGraph runtime would add a second orchestration engine beside NEEL's
existing persistent queue and WorkerRuntime. Before enabling it, the project
must define which long-running stateful workflows genuinely require LangGraph,
avoid duplicate retries/leases, and validate checkpoint persistence and
recovery. This adapter makes the boundary testable first.

## Tests

Run with the repository's normal Python test discovery:

```sh
PYTHONPATH=src python -m unittest discover -s tests/neel_integrations/langgraph -v
```

A passing adapter test proves plan translation only. It does not prove that the
LangGraph SDK is installed, connected, or executing workflows.
