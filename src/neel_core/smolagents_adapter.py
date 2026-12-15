"""Safe adapter boundary for the vendored Hugging Face smolagents library.

NEEL defaults to ToolCallingAgent. CodeAgent/LocalPythonExecutor are deliberately
not exposed here because LocalPythonExecutor is not a security sandbox.
The caller must supply a NEEL-approved model and an explicit allowlisted tool set.
"""
from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Sequence


def _load_tool_calling_agent():
    """Load the pinned vendored dependency lazily; fail closed if it is absent."""
    repository_root = Path(__file__).resolve().parents[2]
    vendored_source = repository_root / "vendor" / "smolagents" / "src"
    if not vendored_source.is_dir():
        raise RuntimeError(
            "Vendored smolagents source is missing. Run the "
            "vendor-smolagents GitHub Actions workflow first."
        )
    source_text = str(vendored_source)
    if source_text not in sys.path:
        sys.path.insert(0, source_text)

    try:
        from smolagents import ToolCallingAgent
    except ImportError as exc:
        raise RuntimeError(
            "smolagents dependencies are not installed. Install the pinned "
            "runtime dependencies in an isolated environment before use."
        ) from exc
    return ToolCallingAgent


def create_neel_tool_agent(
    *,
    model: Any,
    tools: Sequence[Any],
    instructions: str | None = None,
    max_steps: int = 8,
    planning_interval: int | None = None,
):
    """Build a tool-calling agent using a model/provider supplied by NEEL.

    This factory does not select a provider, access credentials, execute code,
    or run the agent. The caller must separately authorize any agent.run call.
    Only NEEL-reviewed tools should be passed in.
    """
    if model is None:
        raise ValueError("A NEEL-approved model instance is required.")
    if not tools:
        raise ValueError("At least one explicitly approved tool is required.")
    if max_steps < 1 or max_steps > 20:
        raise ValueError("max_steps must be between 1 and 20.")

    tool_calling_agent = _load_tool_calling_agent()
    return tool_calling_agent(
        tools=list(tools),
        model=model,
        instructions=instructions,
        max_steps=max_steps,
        planning_interval=planning_interval,
        stream_outputs=False,
    )
