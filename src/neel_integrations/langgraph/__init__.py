"""NEEL-owned, fail-closed LangGraph interoperability boundary.

This package exports declarative graph plans only. It does not import or execute
the third-party LangGraph runtime.
"""
from .adapter import LangGraphPlanAdapter, LangGraphPlanRejected, GraphPlan

__all__ = ["LangGraphPlanAdapter", "LangGraphPlanRejected", "GraphPlan"]
