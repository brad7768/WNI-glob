"""
Event relation type detection for cross-country events.

Classifies the dominant relation between countries in an event as one of:
- "conflict"
- "military activity"
- "sanctions"
- "diplomacy"
- "economic relations"
- "political tensions"
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class RelationResult:
    """Classification result for event relation type."""

    relation_type: str  # one of the labels above


_REL_LABELS = {
    "conflict": "conflict",
    "military activity": "military activity",
    "sanctions": "sanctions",
    "diplomacy": "diplomacy",
    "economic relations": "economic relations",
    "political tensions": "political tensions",
}


def _get_openai_client() -> Any:
    try:
        from openai import OpenAI

        return OpenAI()
    except Exception:
        return None


def _fallback_relation(text: str) -> RelationResult:
    """
    Simple heuristic when no LLM is available.
    """
    if not text or not text.strip():
        return RelationResult(relation_type="political tensions")

    t = text.lower()

    if any(k in t for k in ["clashes", "fighting", "attacked", "shelling", "missile", "airstrike", "war", "battlefront"]):
        return RelationResult(relation_type="conflict")

    if any(k in t for k in ["troops", "military drill", "military exercise", "deployment", "naval exercise", "warships", "fighter jets"]):
        return RelationResult(relation_type="military activity")

    if any(k in t for k in ["sanctions", "embargo", "trade ban", "asset freeze", "tariffs"]):
        return RelationResult(relation_type="sanctions")

    if any(k in t for k in ["talks", "negotiations", "summit", "diplomatic", "ceasefire", "peace deal", "agreement", "mediated by"]):
        return RelationResult(relation_type="diplomacy")

    if any(k in t for k in ["trade deal", "investment", "pipeline", "energy deal", "gas supply", "oil supply", "economic cooperation"]):
        return RelationResult(relation_type="economic relations")

    # Default to political tensions when none of the above fire
    return RelationResult(relation_type="political tensions")


def detect_relation_type(text: str, use_llm: bool = True) -> RelationResult:
    """
    Classify relation type for an event's combined text.
    """
    if not text or not str(text).strip():
        return RelationResult(relation_type="political tensions")

    text = str(text).strip()
    sample = text[:4000]

    if use_llm:
        client = _get_openai_client()
        if client:
            try:
                prompt = f"""You are classifying the type of international relation described in this event.

Given the text below, choose exactly ONE of these labels:
- conflict
- military activity
- sanctions
- diplomacy
- economic relations
- political tensions

Base your choice on what best describes how the countries are interacting.

Respond with ONLY a JSON object (no markdown) of the form:
{{ "relation_type": "<one label from the list>" }}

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
                raw = str(data.get("relation_type", "")).strip().lower()
                if raw in _REL_LABELS:
                    return RelationResult(relation_type=_REL_LABELS[raw])
            except Exception:
                # Fall through to heuristic
                pass

    return _fallback_relation(sample)

