"""
Offline pipeline to generate structured country intelligence profiles.

Sources (intended):
- Wikipedia country pages
- CIA World Factbook
- UN / World Bank country summaries

Flow:
  raw HTML/text → extraction → LLM summarization → country_profiles.json

This module is designed to be run manually (offline) and SHOULD NOT be
imported or called inside FastAPI request handlers.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List

import requests

from .countries import COUNTRIES


@dataclass
class CountrySourceBundle:
    iso2: str
    name: str
    texts: List[str]


def _get_openai_client():
    try:
        from openai import OpenAI

        return OpenAI()
    except Exception:
        return None


def _fetch_wikipedia_extract(country_name: str) -> str:
    """
    Fetch an introductory extract from the country's Wikipedia page.
    Uses the Wikipedia REST API if available.
    """
    try:
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{country_name.replace(' ', '_')}"
        r = requests.get(url, timeout=10)
        if not r.ok:
            return ""
        data = r.json()
        extract = (data.get("extract") or "").strip()
        return extract
    except Exception:
        return ""


def _clean_text(text: str) -> str:
    if not text:
        return ""
    # Collapse whitespace, strip references and brackets crudely
    t = re.sub(r"\s+", " ", text)
    return t.strip()


def _build_source_bundle(iso2: str) -> CountrySourceBundle:
    meta = COUNTRIES.get(iso2, {})
    name = meta.get("name", iso2)
    texts: List[str] = []

    wiki = _fetch_wikipedia_extract(name)
    if wiki:
        texts.append(wiki)

    # Placeholders for future CIA / UN / World Bank integration
    # e.g. texts.append(_fetch_cia_factbook(iso2))
    # For now we rely mainly on Wikipedia summaries.

    cleaned = [_clean_text(t) for t in texts if t]
    return CountrySourceBundle(iso2=iso2, name=name, texts=cleaned)


def _summarize_country(bundle: CountrySourceBundle, client: Any) -> Dict[str, Any]:
    """
    Use OpenAI (gpt-4o-mini) to turn raw country text into a structured profile.
    """
    combined = "\n\n".join(bundle.texts)[:8000]
    if not combined:
        # Fallback minimal structure
        return {
            "name": bundle.name,
            "political_system": "Information not available",
            "historical_background": "",
            "geopolitical_context": [],
            "strategic_doctrine": [],
        }

    prompt = f"""You are building an intelligence brief for the country: {bundle.name}.

Using the raw text below (which may come from Wikipedia or similar sources),
produce a concise, analytic profile with the following JSON structure:

{{
  "name": "...",
  "political_system": "Short description of the current political system",
  "historical_background": "2-3 sentence overview of modern historical trajectory",
  "geopolitical_context": [
    "Bullet-style points on alliances, regional role, security environment"
  ],
  "strategic_doctrine": [
    "Bullet-style points on military, security, and foreign policy doctrine"
  ]
}}

Requirements:
- Response MUST be valid JSON only (no markdown, no commentary).
- Keep each field compact but information-dense.
- Focus on geopolitical relevance, not tourist information.

Raw text:
{combined}
"""

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        content = (resp.choices[0].message.content or "").strip()
        # Strip markdown fence if mistakenly added
        if content.startswith("```"):
            content = content.strip("`")
            if content.lower().startswith("json"):
                content = content[4:].strip()
        data = json.loads(content)
    except Exception:
        # On any failure, fall back to minimal structure using cleaned text
        data = {
            "name": bundle.name,
            "political_system": "Information not available",
            "historical_background": combined[:400],
            "geopolitical_context": [],
            "strategic_doctrine": [],
        }

    # Normalize fields
    name = data.get("name") or bundle.name
    polit = data.get("political_system") or "Information not available"
    hist = data.get("historical_background") or ""

    geo_raw = data.get("geopolitical_context") or []
    if isinstance(geo_raw, str):
        geo_list = [geo_raw]
    else:
        geo_list = [str(x).strip() for x in geo_raw if str(x).strip()]

    strat_raw = data.get("strategic_doctrine") or []
    if isinstance(strat_raw, str):
        strat_list = [strat_raw]
    else:
        strat_list = [str(x).strip() for x in strat_raw if str(x).strip()]

    return {
        "name": name,
        "political_system": polit,
        "historical_background": hist,
        "geopolitical_context": geo_list,
        "strategic_doctrine": strat_list,
    }


def generate_country_profiles(output_path: str | None = None) -> Dict[str, Dict[str, Any]]:
    """
    Main offline entrypoint.

    Iterates over all ISO2 codes in COUNTRIES, fetches raw text, calls OpenAI
    once per country, and writes the resulting profiles to JSON.
    """
    client = _get_openai_client()
    if not client:
        raise RuntimeError("OpenAI client not available. Set OPENAI_API_KEY before running generator.")

    profiles: Dict[str, Dict[str, Any]] = {}

    for iso2 in sorted(COUNTRIES.keys()):
        bundle = _build_source_bundle(iso2)
        profile = _summarize_country(bundle, client)
        profiles[iso2] = profile

    if output_path is None:
        output_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "country_profiles.json")

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(profiles, f, ensure_ascii=False, indent=2)

    return profiles


if __name__ == "__main__":
    generate_country_profiles()

