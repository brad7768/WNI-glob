"""
Geopolitical tension score — weighted signals, normalized 0–100.

Signals (weight): military +30, sanctions +20, protests +15, elections +10, economic crisis +15.
Score is normalized to 0–100 and attached to each country in the pipeline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Weighted signals: each entry (weight, list of patterns). Score summed then normalized 0–100.
# military +30, sanctions +20, protests +15, elections +10, economic crisis +15
TENSION_SIGNALS: list[tuple[int, list[str]]] = [
    (30, ["military"]),
    (20, ["sanctions"]),
    (15, ["protest", "protests"]),
    (10, ["elections", "election"]),
    (15, ["economic crisis", "economic crises"]),
]

# Maximum raw score (all signals present once) for normalization
_RAW_MAX = sum(w for w, _ in TENSION_SIGNALS)  # 90


@dataclass
class TensionResult:
    """Geopolitical tension score result (0–100)."""

    tension_score: int  # 0–100


def _normalize_text(text: str) -> str:
    if not text:
        return ""
    return " " + (str(text).lower().strip()) + " "


def calculate_tension(text: str) -> TensionResult:
    """
    Score based on weighted signals. Each signal contributes at most once.
    Raw sum is normalized to 0–100 (scale by 100/raw_max, then clamp).
    """
    if not text:
        return TensionResult(tension_score=0)

    normalized = _normalize_text(text)
    raw_score = 0

    for weight, patterns in TENSION_SIGNALS:
        for keyword in patterns:
            pattern = r"\b" + re.escape(keyword) + r"\b"
            if re.search(pattern, normalized, re.IGNORECASE):
                raw_score += weight
                break  # count each signal at most once

    # Normalize to 0–100
    if _RAW_MAX <= 0:
        tension_score = 0
    else:
        tension_score = min(100, round(100 * raw_score / _RAW_MAX))
    return TensionResult(tension_score=tension_score)
