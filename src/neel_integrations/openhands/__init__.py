"""NEEL adapter boundary for OpenHands.

This package intentionally does not import or execute the upstream OpenHands SDK.
"""

from .adapter import (
    AdapterPolicy,
    AdapterRejected,
    OpenHandsMissionAdapter,
    PreparedMission,
)

__all__ = [
    "AdapterPolicy",
    "AdapterRejected",
    "OpenHandsMissionAdapter",
    "PreparedMission",
]
