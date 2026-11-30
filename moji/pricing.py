"""Pure local calculations for the cloud-transcription price anchor."""

from __future__ import annotations

import math

from .constants import CLOUD_RATE_USD_PER_MINUTE, USD_JPY_RATE


def cloud_equivalent_cost(
    duration_seconds: float,
    rate_usd_per_minute: float = CLOUD_RATE_USD_PER_MINUTE,
    usd_jpy_rate: float = USD_JPY_RATE,
) -> dict[str, float]:
    """Return the local USD/JPY equivalent of per-minute cloud transcription."""
    values = (float(duration_seconds), float(rate_usd_per_minute), float(usd_jpy_rate))
    if any(not math.isfinite(value) for value in values):
        raise ValueError("duration and rates must be finite numbers")
    if duration_seconds < 0 or rate_usd_per_minute < 0 or usd_jpy_rate < 0:
        raise ValueError("duration and rates must be non-negative")

    minutes = float(duration_seconds) / 60.0
    usd = minutes * float(rate_usd_per_minute)
    jpy = usd * float(usd_jpy_rate)
    return {"minutes": minutes, "usd": usd, "jpy": jpy}


def format_cost_usd_jpy(cost: dict[str, float]) -> str:
    """Format a cost dictionary in a compact bilingual currency presentation."""
    return f"${cost['usd']:.2f} / ¥{cost['jpy']:.0f}"
