"""
Geopolitical actor extraction for event clusters.

Detects key leaders, organizations, and alliances mentioned in the text.
Examples: "Putin", "NATO", "European Union", "Pentagon", "Xi Jinping".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, List


@dataclass
class ActorsResult:
    """Extraction result for geopolitical actors."""

    actors: list[str]


def _get_openai_client() -> Any:
    try:
        from openai import OpenAI

        return OpenAI()
    except Exception:
        return None


_KNOWN_ACTORS = [
    "Putin",
    "Vladimir Putin",
    "Xi Jinping",
    "NATO",
    "European Union",
    "EU",
    "Pentagon",
    "White House",
    "Kremlin",
    "United Nations",
    "UN",
]


def _heuristic_actors(text: str) -> list[str]:
    """Very simple heuristic extraction without an LLM."""
    if not text or not text.strip():
        return []
    found: list[str] = []
    t = text
    for name in _KNOWN_ACTORS:
        # Case-insensitive whole-phrase match
        pattern = r"\\b" + re.escape(name) + r"\\b"
        if re.search(pattern, t, flags=re.IGNORECASE):
            if name not in found:
                found.append(name)
    return found


def detect_actors(text: str, use_llm: bool = True) -> ActorsResult:
    """
    Detect geopolitical actors (leaders, organizations, alliances) in text.
    Returns a unique, sorted list of short actor names.
    """
    if not text or not str(text).strip():
        return ActorsResult(actors=[])

    text = str(text).strip()
    sample = text[:4000]

    # Try LLM-based extraction first
    if use_llm:
        client = _get_openai_client()
        if client:
            try:
                prompt = f"""You are extracting geopolitical actors from news text.

Actors include:
- Leaders (e.g. "Vladimir Putin", "Xi Jinping")
- Organizations and alliances (e.g. "NATO", "European Union", "Pentagon", "United Nations")

From the text below, extract a concise list of the most important actors.

Respond with ONLY a JSON object (no markdown) of the form:
{{ "actors": ["Putin", "NATO", "European Union"] }}

Text:
{sample}
"""
                r = client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[{"role": "user", "content": prompt}],
                )
                content = (r.choices[0].message.content or "").strip()
                if content.startswith("```"):
                    content = content.strip("`")
                    if content.lower().startswith("json"):
                        content = content[4:].strip()
                data = json.loads(content)
                raw_actors = data.get("actors", []) or []
                if not isinstance(raw_actors, list):
                    raw_actors = []
                cleaned: list[str] = []
                for v in raw_actors:
                    try:
                        name = str(v).strip()
                    except Exception:
                        continue
                    if name and name not in cleaned:
                        cleaned.append(name)
                return ActorsResult(actors=cleaned)
            except Exception:
                # Fall through to heuristic
                pass

    # Heuristic / fallback
    return ActorsResult(actors=_heuristic_actors(sample))

