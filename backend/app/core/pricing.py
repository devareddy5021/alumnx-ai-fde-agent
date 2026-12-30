"""Configurable token pricing and USD cost calculation."""

from __future__ import annotations

from typing import Dict, Optional

from app.core.config import get_settings


def estimate_cost_usd(
    model_name: str,
    input_tokens: int,
    output_tokens: int,
    pricing_table: Optional[Dict[str, Dict[str, float]]] = None,
) -> float:
    """Compute estimated USD cost from per-1M token rates."""
    table = pricing_table if pricing_table is not None else get_settings().model_pricing
    rates = table.get(model_name)
    if rates is None:
        # Fallback to prefix match (e.g., gemini-2.5-flash-preview -> gemini-2.5-flash)
        for key, candidate in table.items():
            if model_name.startswith(key):
                rates = candidate
                break
    if rates is None:
        return 0.0

    in_rate = float(rates.get("input", 0.0))
    out_rate = float(rates.get("output", 0.0))
    cost = (max(0, input_tokens) / 1_000_000.0) * in_rate + (
        max(0, output_tokens) / 1_000_000.0
    ) * out_rate
    return round(cost, 8)


def approximate_token_count(text: str) -> int:
    """Conservative fallback token estimator when provider omits usage metadata."""
    if not text:
        return 0
    return max(1, int(round(len(text) / 4.0)))
