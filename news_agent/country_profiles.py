"""
Loader for pre-generated country intelligence profiles.

Profiles are generated offline by news_agent/country_profile_generator.py
into data/country_profiles.json and loaded here at runtime.
"""

from __future__ import annotations

import json
import os
from typing import Dict, Any

from .countries import COUNTRY_REGION


CountryProfile = Dict[str, Any]


def _default_profile(code: str) -> CountryProfile:
    name, region = COUNTRY_REGION.get(code, (code, ""))
    return {
        "name": name,
        "political_system": "Information not available",
        "historical_background": "",
        "geopolitical_context": [],
        "strategic_doctrine": [],
        "region": region,
    }


def _load_country_profiles() -> Dict[str, CountryProfile]:
    root = os.path.dirname(os.path.dirname(__file__))
    path = os.path.join(root, "data", "country_profiles.json")

    if not os.path.exists(path):
        # Fallback: build minimal profiles from COUNTRY_REGION only
        return {code: _default_profile(code) for code in COUNTRY_REGION.keys()}

    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return {code: _default_profile(code) for code in COUNTRY_REGION.keys()}

    profiles: Dict[str, CountryProfile] = {}
    for code, data in raw.items():
        if not isinstance(data, dict):
            continue
        base = _default_profile(code)
        # Normalize fields and allow lists for geo/strategic context
        name = data.get("name") or base["name"]
        polit = data.get("political_system") or base["political_system"]
        hist = data.get("historical_background") or base["historical_background"]

        geo_raw = data.get("geopolitical_context", base["geopolitical_context"])
        if isinstance(geo_raw, str):
            geo_list = [geo_raw]
        else:
            geo_list = [str(x).strip() for x in (geo_raw or []) if str(x).strip()]

        strat_raw = data.get("strategic_doctrine", base["strategic_doctrine"])
        if isinstance(strat_raw, str):
            strat_list = [strat_raw]
        else:
            strat_list = [str(x).strip() for x in (strat_raw or []) if str(x).strip()]

        profile = {
            "name": name,
            "political_system": polit,
            "historical_background": hist,
            "geopolitical_context": geo_list,
            "strategic_doctrine": strat_list,
            "region": base["region"],
        }
        profiles[code] = profile

    # Ensure all known codes exist
    for code in COUNTRY_REGION.keys():
        if code not in profiles:
            profiles[code] = _default_profile(code)

    return profiles


COUNTRY_PROFILES: Dict[str, CountryProfile] = _load_country_profiles()

