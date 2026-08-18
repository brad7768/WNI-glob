"""
Propaganda detection — identify emotional manipulation, nationalistic framing,
blame narratives, and propaganda tone in text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class PropagandaResult:
    """Result of propaganda detection on a text."""

    bias_score: int  # 0–100
    detected_patterns: list[str] = field(default_factory=list)


# Pattern categories for keyword/regex-based detection (fallback when no LLM)
EMOTIONAL_MANIPULATION = [
    r"\b(horrific|atrocity|brutal|savagely|innocent victims)\b",
    r"\b(heroic|glorious|triumphant|brave defenders)\b",
    r"\b(cowardly|traitor|enemy of the people)\b",
]
NATIONALISTIC_FRAMING = [
    r"\b(our nation|our country|patriotic duty|national interest)\b",
    r"\b(foreign aggression|external threat|them vs us)\b",
    r"\b(sovereignty|fatherland|motherland)\b",
]
BLAME_NARRATIVES = [
    r"\b(blame(s)?|fault of|responsible for the crisis)\b",
    r"\b(they (must|will) pay|held accountable)\b",
    r"\b(scapegoat|conspiracy by)\b",
]
PROPAGANDA_TONE = [
    r"\b(regime|dictator|tyrant|oppressor)\b",
    r"\b(propaganda|disinformation|fake news)\b",
    r"\b(undoubtedly|clearly|obviously).{0,50}(enemy|aggressor)\b",
]


def _get_openai_client() -> Any:
    try:
        from openai import OpenAI
        return OpenAI()
    except Exception:
        return None


def _score_by_patterns(text: str) -> tuple[int, list[str]]:
    """Rule-based fallback: count matches and return 0–100 score + pattern names."""
    if not text or not text.strip():
        return 0, []
    text_lower = text.lower()
    patterns_found: list[str] = []
    total_hits = 0

    for pattern in EMOTIONAL_MANIPULATION:
        if re.search(pattern, text_lower, re.I):
            total_hits += 2
            patterns_found.append("emotional_manipulation")
            break
    for pattern in NATIONALISTIC_FRAMING:
        if re.search(pattern, text_lower, re.I):
            total_hits += 2
            patterns_found.append("nationalistic_framing")
            break
    for pattern in BLAME_NARRATIVES:
        if re.search(pattern, text_lower, re.I):
            total_hits += 2
            patterns_found.append("blame_narrative")
            break
    for pattern in PROPAGANDA_TONE:
        if re.search(pattern, text_lower, re.I):
            total_hits += 2
            patterns_found.append("propaganda_tone")
            break

    # Normalize to 0–100 (cap at 100)
    score = min(100, total_hits * 15)
    return score, list(dict.fromkeys(patterns_found))


def detect_propaganda(text: str, use_llm: bool = True) -> PropagandaResult:
    """
    Detect propaganda indicators in text.
    Returns bias_score (0–100) and list of detected_patterns.
    """
    if not text or not str(text).strip():
        return PropagandaResult(bias_score=0, detected_patterns=[])

    text = str(text).strip()
    sample = text[:4000]  # limit for API

    if use_llm:
        client = _get_openai_client()
        if client:
            try:
                prompt = f"""Analyze this text for propaganda indicators. Consider:
1. Emotional manipulation (loaded language, fear/anger triggers)
2. Nationalistic framing (us vs them, national superiority)
3. Blame narratives (scapegoating, single-cause attribution)
4. Propaganda tone (demonization, absolutes, lack of sourcing)

Respond with ONLY a JSON object (no markdown), with keys:
- "bias_score": number 0-100 (0=neutral, 100=heavy propaganda)
- "detected_patterns": list of short labels, e.g. ["emotional_manipulation", "blame_narrative"]

Text:
{sample}
"""
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role": "user", "content": prompt}],
                )
                content = (r.choices[0].message.content or "").strip()
                # Strip markdown code block if present
                if content.startswith("```"):
                    content = re.sub(r"^```\w*\n?", "", content).rstrip("`").strip()
                import json
                data = json.loads(content)
                score = int(data.get("bias_score", 0))
                score = max(0, min(100, score))
                patterns = list(data.get("detected_patterns", []))
                if isinstance(patterns, list):
                    patterns = [str(p) for p in patterns]
                else:
                    patterns = []
                return PropagandaResult(bias_score=score, detected_patterns=patterns)
            except Exception:
                pass

    # Fallback: rule-based
    score, patterns = _score_by_patterns(text)
    return PropagandaResult(bias_score=score, detected_patterns=patterns)
