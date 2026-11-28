"""Small, deterministic geometric calculations for preliminary quantity checks.

These functions do not perform structural design or certify construction quantities.
"""
from __future__ import annotations

import math
from typing import Any


MAX_DIMENSION_M = 1000.0


def validate_rectangular_concrete_volume(payload: dict[str, Any]) -> tuple[float, float, float]:
    """Validate a rectangular-prism concrete-volume payload in metres."""
    required = {"length_m", "width_m", "thickness_m"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError("payload must contain length_m, width_m and thickness_m only")
    values = []
    for key in ("length_m", "width_m", "thickness_m"):
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be a numeric value in metres")
        if not math.isfinite(value) or value <= 0 or value > MAX_DIMENSION_M:
            raise ValueError(f"{key} must be finite and between 0 and {MAX_DIMENSION_M} metres")
        values.append(float(value))
    return values[0], values[1], values[2]


def calculate_rectangular_concrete_volume(payload: dict[str, Any]) -> dict[str, Any]:
    """Calculate gross geometric volume for a rectangular prism only."""
    length, width, thickness = validate_rectangular_concrete_volume(payload)
    volume = length * width * thickness
    if not math.isfinite(volume):
        raise ValueError("calculated volume is outside the supported numeric range")
    return {
        "calculation": "rectangular_concrete_volume",
        "calculation_version": "0.1.0",
        "dimensions_m": {"length": length, "width": width, "thickness": thickness},
        "volume_m3": round(volume, 6),
        "volume_liters": round(volume * 1000, 3),
        "assumptions": [
            "rectangular_prism_geometry",
            "all_dimensions_are_metres",
            "openings_and_voids_are_not_deducted",
            "waste_factor_is_not_included",
        ],
        "engineering_review_required": True,
        "validation": "geometric_quantity_only",
    }
