"""
Media narrative detection for event clusters.

Detects multiple narratives present in the text and returns:
{
    "dominant_narrative": "...",
    "secondary_narratives": []
}

Possible labels:
- "Western narrative"
- "Russian narrative"
- "Chinese narrative"
- "Neutral reporting"
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class NarrativeResult:
    """Classification result for media narrative."""

    dominant_narrative: str  # one of the four labels above
    secondary_narratives: list[str]


_LABELS = {
    "western narrative": "Western narrative",
    "russian narrative": "Russian narrative",
    "chinese narrative": "Chinese narrative",
    "neutral reporting": "Neutral reporting",
}


def _get_openai_client() -> Any:
    try:
        from openai import OpenAI

        return OpenAI()
    except Exception:
        return None


def _fallback_narratives(text: str) -> NarrativeResult:
    """
    Very simple heuristic fallback when no LLM is available.
    Prefers explicit cues; otherwise returns Neutral reporting.
    """
    if not text or not text.strip():
        return NarrativeResult(dominant_narrative="Neutral reporting", secondary_narratives=[])

    t = text.lower()
    present: list[str] = []

    # Russian cues
    if any(k in t for k in ["kremlin", "rt.com", "sputnik", "moscow said", "russian state media"]):
        present.append("Russian narrative")

    # Chinese cues
    if any(k in t for k in ["xinhua", "people's daily", "cctv", "beijing said", "chinese state media"]):
        present.append("Chinese narrative")

    # Western cues
    if any(
        k in t
        for k in [
            "nato",
            "the pentagon",
            "white house",
            "european union",
            "eu officials",
            "us officials",
        ]
    ):
        present.append("Western narrative")

    if not present:
        return NarrativeResult(dominant_narrative="Neutral reporting", secondary_narratives=[])

    dominant = present[0]
    secondary = [p for p in present[1:] if p != dominant]
    return NarrativeResult(dominant_narrative=dominant, secondary_narratives=secondary)


def detect_narrative(text: str, use_llm: bool = True) -> NarrativeResult:
    """
    Classify media narratives for a block of text.
    Returns dominant_narrative and secondary_narratives.
    """
    if not text or not str(text).strip():
        return NarrativeResult(dominant_narrative="Neutral reporting", secondary_narratives=[])

    text = str(text).strip()
    sample = text[:4000]

    if use_llm:
        client = _get_openai_client()
        if client:
            try:
                prompt = f"""You are classifying media narratives about geopolitics.

Given the text below, detect which of these narratives are present (one or more):
- Western narrative
- Russian narrative
- Chinese narrative
- Neutral reporting

Then choose ONE of them as the dominant narrative (the most important or most strongly expressed),
and list any other present narratives as secondary.

Respond with ONLY a JSON object (no markdown) of the form:
{{
  "dominant_narrative": "<one label>",
  "secondary_narratives": ["<label>", ...]
}}

Text:
{sample}
"""
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role": "user", "content": prompt}],
                )
                content = (r.choices[0].message.content or "").strip()
                if content.startswith("```"):
                    # Strip markdown fence if present
                    content = content.strip("`")
                    if content.lower().startswith("json"):
                        content = content[4:].strip()
                data = json.loads(content)
                raw_dom = str(data.get("dominant_narrative", "")).strip().lower()
                raw_secs = data.get("secondary_narratives", []) or []
                if not isinstance(raw_secs, list):
                    raw_secs = []
                if raw_dom in _LABELS:
                    dominant = _LABELS[raw_dom]
                    secondary: list[str] = []
                    for v in raw_secs:
                        try:
                            key = str(v).strip().lower()
                        except Exception:
                            continue
                        if key in _LABELS:
                            lbl = _LABELS[key]
                            if lbl != dominant and lbl not in secondary:
                                secondary.append(lbl)
                    return NarrativeResult(dominant_narrative=dominant, secondary_narratives=secondary)
            except Exception:
                # Fall through to heuristic
                pass

    return _fallback_narratives(sample)

