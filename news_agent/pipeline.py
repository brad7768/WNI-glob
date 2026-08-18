"""
Pipeline: collect articles → group by country → summarize per country → brief.

Extended intelligence pipeline:
  collect articles → deduplicate → cluster events → detect propaganda
  → generate summaries → calculate tension score → structured briefing.
"""

import logging
import re
from collections import defaultdict
from datetime import timedelta
from typing import Any

from .collector import Article, collect_articles
from .countries import COUNTRIES
from .country_profiles import COUNTRY_PROFILES
from .summarizer import summarize_country
from .cluster import Clusterer
from .cooccurrence import compute_cooccurrence_arcs, get_mentioned_countries

logger = logging.getLogger(__name__)

# Intelligence pipeline components (optional imports to avoid breaking if new deps missing)
try:
    from .ingestion_engine import ingest_articles
except ImportError:
    ingest_articles = None
try:
    from .event_cluster import cluster_articles_into_events, ClusteredEvent
except ImportError:
    cluster_articles_into_events = None
    ClusteredEvent = None
try:
    from .propaganda_detector import detect_propaganda
except ImportError:
    detect_propaganda = None
try:
    from .narrative_detector import detect_narrative
except ImportError:
    detect_narrative = None
try:
    from .tension_engine import calculate_tension
except ImportError:
    calculate_tension = None
try:
    from .actor_extractor import detect_actors
except ImportError:
    detect_actors = None
try:
    from .relation_detector import detect_relation_type
except ImportError:
    detect_relation_type = None


def _article_to_dict(a: Article) -> dict:
    """Serialize Article for JSON/output."""
    out = {
        "id": a.id,
        "title": a.title,
        "url": a.url,
        "source": a.source,
        "content": (a.content or "")[:500],
        "published_at": a.published_at.isoformat() if a.published_at else None,
    }
    if getattr(a, "event_type", ""):
        out["event_type"] = a.event_type
    return out


def generate_brief() -> dict:
    """
    Collect articles, group by country, cluster by headline similarity, summarize each country.
    Returns brief[code] = { "name", "summary", "tension_score", "event_count", "items" }.
    event_count = number of main events (clusters) detected for that country.
    Items are representative articles for major clusters (events) in that country.
    Always returns structured data for every country in COUNTRIES so /generate never returns {}.
    """
    articles = collect_articles()
    logger.info("generate_brief: collected %s articles.", len(articles))

    grouped: dict[str, list[Article]] = defaultdict(list)
    for a in articles:
        code = getattr(a, "country", None) or ""
        if code:
            grouped[code].append(a)

    # Build brief for countries that have articles: cluster by headline similarity, detect main events
    clusterer = Clusterer(min_cluster_size=1, similarity_threshold=0.25)
    brief: dict = {}
    for code, items in grouped.items():
        country_name = COUNTRIES.get(code, {}).get("name", code)
        # 1) Cluster articles by topic (headline similarity) → main events per country
        clusters = clusterer.cluster(items)
        event_count = len(clusters)
        representatives: list[Article] = []
        for cluster in clusters:
            if not cluster:
                continue
            representatives.append(clusterer.get_representative(cluster))
        # limit items to a few key events for response
        representatives = representatives[:5] if representatives else items[:5]

        # 2) Summary from representative articles
        summary = summarize_country(country_name, representatives)

        # 3) Geopolitical tension score from all articles' text
        tension_score = 0
        if calculate_tension:
            try:
                text_parts: list[str] = []
                for a in items:
                    text_parts.append((a.title or "") + " " + (a.content or ""))
                combined_text = " ".join(text_parts)[:15000]
                tension_score = calculate_tension(combined_text).tension_score
            except Exception:
                tension_score = 0

        brief[code] = {
            "name": country_name,
            "summary": summary,
            "tension_score": tension_score,
            "event_count": event_count,
            "items": [_article_to_dict(a) for a in representatives],
        }
        logger.debug("generate_brief: %s (%s) events=%s items=%s.", code, country_name, event_count, len(items))

    # Ensure every country in COUNTRIES has an entry so response is never empty
    for code, meta in COUNTRIES.items():
        if code not in brief:
            country_name = meta.get("name", code)
            brief[code] = {
                "name": country_name,
                "summary": "No articles available for this country.",
                "tension_score": 0,
                "event_count": 0,
                "items": [],
            }

    # Arcs: countries mentioned together in headlines (for globe conflict arcs)
    try:
        arc_pairs = compute_cooccurrence_arcs(articles, max_arcs=25)
        brief["arcs"] = [{"from": c1, "to": c2} for c1, c2 in arc_pairs]
    except Exception as e:
        logger.debug("Co-occurrence arcs failed: %s", e)
        brief["arcs"] = []

    n_arcs = len(brief.get("arcs", []))
    logger.info(
        "generate_brief: returning %s countries (%s with articles), %s arcs.",
        len([k for k in brief if k != "arcs"]),
        len(grouped),
        n_arcs,
    )
    return brief


# --- Intelligence pipeline: full flow ---


def _event_to_dict(evt: Any) -> dict:
    """Serialize ClusteredEvent (or event-like object) for API."""
    articles = getattr(evt, "articles", []) or []
    narrative_obj = getattr(evt, "narrative", None)
    if isinstance(narrative_obj, dict):
        dominant = narrative_obj.get("dominant_narrative", "Neutral reporting")
        secondary = narrative_obj.get("secondary_narratives", []) or []
        # Divergence: more than one distinct narrative present
        labels = {dominant, *[s for s in secondary if s]}
        narrative_divergence = len(labels) > 1
        narrative_payload = {
            "dominant_narrative": narrative_obj.get("dominant_narrative", "Neutral reporting"),
            "secondary_narratives": list(secondary),
        }
    else:
        # Backwards-compat: string narrative stored directly on evt
        label = narrative_obj if isinstance(narrative_obj, str) and narrative_obj else "Neutral reporting"
        narrative_divergence = False
        narrative_payload = {"dominant_narrative": label, "secondary_narratives": []}

    # Event duration: compute from article timestamps
    all_times = [a.published_at for a in articles if getattr(a, "published_at", None)]
    if all_times:
        start_ts = min(all_times)
        latest_ts = max(all_times)
        duration_hours = max(
            0.0, (latest_ts - start_ts).total_seconds() / 3600.0
        )
    else:
        start_ts = None
        latest_ts = None
        duration_hours = 0.0

    # Timeline: merge duplicate developments by clustering very similar headlines
    timeline_items: list[dict] = []

    def _article_time_key(a: Article) -> tuple:
        ts = getattr(a, "published_at", None)
        return (ts is None, ts)  # None last

    try:
        sorted_articles = sorted(articles, key=_article_time_key)
    except Exception:
        sorted_articles = list(articles)

    def _normalize_headline(title: str) -> str:
        t = (title or "").lower()
        # Remove punctuation / special chars, keep alphanumerics and spaces
        t = re.sub(r"[^a-z0-9\s]", " ", t)
        words = [w for w in t.split() if w]
        return " ".join(words[:10])

    clusters: dict[str, list[Article]] = {}
    for a in sorted_articles:
        key = _normalize_headline(a.title or "")
        if not key:
            key = (a.title or "").strip().lower()
        clusters.setdefault(key, []).append(a)

    # Build one timeline entry per cluster (oldest first), limit to 20 entries
    def _cluster_time(arts: list[Article]) -> tuple:
        # Earliest non-None timestamp; if all None, put at the end
        times = [getattr(x, "published_at", None) for x in arts if getattr(x, "published_at", None)]
        if not times:
            return (True, None)
        return (False, min(times))

    cluster_items: list[tuple[tuple, list[Article]]] = []
    for _, arts in clusters.items():
        cluster_items.append((_cluster_time(arts), arts))

    cluster_items.sort(key=lambda x: x[0])

    for _, arts in cluster_items[:20]:
        # Representative time: earliest timestamp in cluster (or None)
        ts_list = [a.published_at for a in arts if getattr(a, "published_at", None)]
        ts = min(ts_list) if ts_list else None
        # Example headline: longest non-empty title in the cluster
        titles = [a.title or "" for a in arts if (a.title or "").strip()]
        example_headline = max(titles, key=len) if titles else (arts[0].title if arts else "")

        # Importance score for this timeline development (0–100)
        n = len(arts)
        base = min(50, n * 10)  # many matching articles → more important (cap 50)

        text_parts: list[str] = [example_headline]
        for a in arts:
            text_parts.append((a.title or "") + " " + (a.content or ""))
        text = " ".join(text_parts).lower()

        # Conflict / crisis keywords
        conflict_hits = 0
        for kw in [
            "war",
            "attack",
            "airstrike",
            "missile",
            "shelling",
            "clashes",
            "offensive",
            "invasion",
            "conflict",
            "protest",
            "protests",
            "riot",
        ]:
            if kw in text:
                conflict_hits += 1
        conflict_score = min(30, conflict_hits * 6)

        # Diversity of sources
        unique_sources = { (a.source or "").strip() for a in arts if (a.source or "").strip() }
        src_count = len(unique_sources)
        diversity_score = min(20, src_count * 5)

        importance = max(0, min(100, base + conflict_score + diversity_score))

        timeline_items.append(
            {
                "time": ts.isoformat() if ts else None,
                "headline": example_headline,
                "importance": importance,
            }
        )

    return {
        "event_id": getattr(evt, "event_id", ""),
        "country": getattr(evt, "country", ""),
        "countries": getattr(evt, "countries", [getattr(evt, "country", "")] if getattr(evt, "country", "") else []),
        "headline_summary": getattr(evt, "headline_summary", ""),
        "narrative": narrative_payload,
        "narrative_divergence": narrative_divergence,
        "importance_score": getattr(evt, "importance_score", 0),
        "start_time": start_ts.isoformat() if start_ts else None,
        "latest_update": latest_ts.isoformat() if latest_ts else None,
        "duration_hours": duration_hours,
        "relation_type": getattr(evt, "relation_type", None),
        "actors": getattr(evt, "actors", []),
        "timeline": timeline_items,
        "articles": [_article_to_dict(a) for a in articles[:10]],
    }


def _score_event_importance(evt: Any) -> int:
    """
    Heuristic importance score (0–100) for an event based on:
    - number of articles
    - military keywords
    - economic impact
    - political significance
    """
    arts = getattr(evt, "articles", []) or []
    n_articles = len(arts)

    # Base from article count (log-ish scaling, cap at 40)
    base = min(40, n_articles * 5)

    text_parts: list[str] = [getattr(evt, "headline_summary", "") or ""]
    for a in arts:
        text_parts.append((a.title or "") + " " + (a.content or ""))
    text = " ".join(text_parts).lower()

    # Military keywords
    military_hits = 0
    for kw in ["military", "troops", "airstrike", "missile", "shelling", "combat", "offensive", "invasion"]:
        if kw in text:
            military_hits += 1
    military_score = min(25, military_hits * 6)

    # Economic impact
    econ_hits = 0
    for kw in ["sanctions", "tariffs", "trade war", "stock market", "currency", "inflation", "recession", "economic crisis"]:
        if kw in text:
            econ_hits += 1
    econ_score = min(20, econ_hits * 5)

    # Political significance
    pol_hits = 0
    for kw in ["election", "elections", "referendum", "coup", "parliament", "prime minister", "president", "government collapse"]:
        if kw in text:
            pol_hits += 1
    pol_score = min(15, pol_hits * 5)

    raw = base + military_score + econ_score + pol_score
    return max(0, min(100, raw))


def run_intelligence_pipeline(
    max_articles: int = 10_000,
    use_ingestion_engine: bool = True,
) -> dict[str, Any]:
    """
    Full intelligence pipeline:
      collect articles → deduplicate → cluster events → detect propaganda
      → generate summaries → calculate tension score → return structured briefing.

    Returns:
      {
        "country_code": {
          "summary": str,
          "events": list of { event_id, country, headline_summary, articles },
          "tension_score": int (0-100),
          "bias_detected": bool
        }
      }
    """
    # 1. Collect articles (with deduplication; ingestion_engine does cache + dedupe)
    if use_ingestion_engine and ingest_articles:
        articles = ingest_articles(max_articles=max_articles, use_cache=True)
    else:
        articles = collect_articles()

    if not articles:
        return {}

    # 2. Cluster into events
    if cluster_articles_into_events and ClusteredEvent:
        events_list = cluster_articles_into_events(articles, similarity_threshold=0.75)
    else:
        # Fallback: one event per article, grouped by country
        events_list = []
        for a in articles:
            evt = type("ClusteredEvent", (), {
                "event_id": a.id or "e1",
                "country": a.country or "",
                "headline_summary": a.title,
                "articles": [a],
            })()
            events_list.append(evt)

    # 3. Detect cross-country events and group by all relevant countries
    by_country: dict[str, list[ClusteredEvent]] = defaultdict(list)
    for evt in events_list:
        evt_articles = getattr(evt, "articles", []) or []
        # Base countries: any country codes already on the event or its articles
        codes: set[str] = set()
        primary = getattr(evt, "country", None) or ""
        if primary:
            codes.add(primary)
        for a in evt_articles:
            if getattr(a, "country", None):
                codes.add(a.country)
        # Also infer from mentions in titles + content
        text_parts: list[str] = [getattr(evt, "headline_summary", "") or ""]
        for a in evt_articles:
            text_parts.append((a.title or "") + " " + (a.content or ""))
        mentioned = get_mentioned_countries(" ".join(text_parts))
        codes.update({c for c in mentioned if c and len(c) == 2})
        # Ensure we have at least one country if the event had one originally
        if not codes and primary:
            codes.add(primary)
        # Store the full set on the event for API
        setattr(evt, "countries", sorted(codes))
        # Link event under each country
        for c in codes:
            by_country[c].append(evt)

    # 4. Per country: detect propaganda, classify narrative per event, generate summary, tension score
    result: dict[str, Any] = {}
    for code, country_events in by_country.items():
        country_name = COUNTRIES.get(code, {}).get("name", code)
        all_articles: list[Article] = []
        combined_text_parts: list[str] = []
        for evt in country_events:
            arts = getattr(evt, "articles", [])
            all_articles.extend(arts)
            combined_text_parts.append(getattr(evt, "headline_summary", "") or "")
            for a in arts:
                combined_text_parts.append((a.title or "") + " " + (a.content or ""))
        combined_text = " ".join(combined_text_parts)[:15000]

        # Narrative + relation classification per event (and per-event importance / actors)
        for evt in country_events:
            # Importance score per event (0–100)
            try:
                setattr(evt, "importance_score", _score_event_importance(evt))
            except Exception:
                setattr(evt, "importance_score", getattr(evt, "importance_score", 0))

            # Combined text for this event (headline + all articles)
            evt_articles = getattr(evt, "articles", []) or []
            parts: list[str] = [getattr(evt, "headline_summary", "") or ""]
            for a in evt_articles:
                parts.append((a.title or "") + " " + (a.content or ""))
            text_for_evt = " ".join(parts)[:4000]

            # Narrative classification if detector is available
            if detect_narrative:
                try:
                    narrative_result = detect_narrative(text_for_evt, use_llm=True)
                    # Store as a plain dict so it serializes cleanly
                    payload = {
                        "dominant_narrative": getattr(
                            narrative_result, "dominant_narrative", "Neutral reporting"
                        ),
                        "secondary_narratives": list(
                            getattr(narrative_result, "secondary_narratives", []) or []
                        ),
                    }
                    setattr(evt, "narrative", payload)
                except Exception:
                    # If anything fails, leave narrative as default
                    if not getattr(evt, "narrative", None):
                        setattr(
                            evt,
                            "narrative",
                            {"dominant_narrative": "Neutral reporting", "secondary_narratives": []},
                        )

            # Relation type classification (conflict / military activity / sanctions / diplomacy / economic relations / political tensions)
            if detect_relation_type:
                try:
                    rel = detect_relation_type(text_for_evt, use_llm=True)
                    setattr(evt, "relation_type", getattr(rel, "relation_type", None))
                except Exception:
                    if not getattr(evt, "relation_type", None):
                        setattr(evt, "relation_type", None)

            # Geopolitical actor extraction (leaders, organizations, alliances)
            if detect_actors:
                try:
                    actors_result = detect_actors(text_for_evt, use_llm=True)
                    actors_list = list(getattr(actors_result, "actors", []) or [])
                    setattr(evt, "actors", actors_list)
                except Exception:
                    if not getattr(evt, "actors", None):
                        setattr(evt, "actors", [])

        # Propaganda detection
        bias_detected = False
        if detect_propaganda:
            try:
                prop = detect_propaganda(combined_text or country_name, use_llm=True)
                bias_detected = (prop.bias_score or 0) >= 50
            except Exception:
                pass

        # Summary
        summary = summarize_country(country_name, all_articles[:50])

        # Tension score
        tension_score = 0
        if calculate_tension:
            try:
                tension_score = calculate_tension(combined_text).tension_score
            except Exception:
                pass

        result[code] = {
            "summary": summary,
            "events": [_event_to_dict(evt) for evt in country_events],
            "tension_score": tension_score,
            "bias_detected": bias_detected,
        }

    # Arcs: cross-country events → conflict arcs for globe (+ crisis signals)
    try:
        pair_strengths: dict[tuple[str, str], float] = defaultdict(float)
        pair_events: dict[tuple[str, str], list[tuple[object, float]]] = defaultdict(list)

        for evt in events_list:
            codes = getattr(evt, "countries", None) or []
            codes = [c for c in codes if c and len(c) == 2]
            if len(codes) < 2:
                continue

            arts = getattr(evt, "articles", []) or []
            n_articles = len(arts)
            importance = float(getattr(evt, "importance_score", 0) or 0)

            # Duration (hours) — recompute defensively and also latest timestamp
            times = [a.published_at for a in arts if getattr(a, "published_at", None)]
            if times:
                earliest = min(times)
                latest = max(times)
                dur_hours = max(0.0, (latest - earliest).total_seconds() / 3600.0)
                event_time = latest
            else:
                dur_hours = 0.0
                event_time = None

            # Raw strength: importance + contribution from article count + duration
            raw = importance + min(25.0, n_articles * 3.0) + min(25.0, dur_hours)
            if raw <= 0:
                continue

            for i in range(len(codes)):
                for j in range(i + 1, len(codes)):
                    c1, c2 = sorted((codes[i], codes[j]))
                    key = (c1, c2)
                    pair_strengths[key] += raw
                    if event_time is not None:
                        pair_events[key].append((event_time, importance))

        arcs = []
        if pair_strengths:
            max_raw = max(pair_strengths.values())

            for (c1, c2), val in pair_strengths.items():
                strength = int(round(100.0 * val / max_raw)) if max_raw > 0 else 0
                strength = max(0, min(100, strength))

                # Crisis detection: multiple high-importance events within 24 hours
                events_meta = pair_events.get((c1, c2), [])
                crisis_signal = False
                risk_level = 0
                if len(events_meta) >= 2:
                    # Sort by time
                    events_meta.sort(key=lambda x: x[0])
                    times_only = [t for (t, imp) in events_meta]
                    latest_time = times_only[-1]
                    # Consider events in the last 24h window
                    window_start = latest_time - timedelta(hours=24)
                    window_events = [(t, imp) for (t, imp) in events_meta if t >= window_start]
                    high_importance = [imp for (_, imp) in window_events if imp >= 60.0]
                    if len(high_importance) >= 2:
                        crisis_signal = True
                        avg_imp = sum(high_importance) / len(high_importance)
                        # Risk level scaled by number of high-importance events and their average importance
                        risk_raw = min(100.0, avg_imp * 0.7 + (len(high_importance) - 1) * 15.0)
                        risk_level = int(round(max(0.0, risk_raw)))

                arcs.append(
                    {
                        "from": c1,
                        "to": c2,
                        "strength": strength,
                        "crisis_signal": crisis_signal,
                        "risk_level": risk_level,
                    }
                )

            # Sort strongest arcs first, cap for frontend
            arcs.sort(key=lambda x: x["strength"], reverse=True)
            result["arcs"] = arcs[:40]
        else:
            result["arcs"] = []
    except Exception:
        result["arcs"] = []

    return result


def run_intelligence_pipeline_with_metadata(
    max_articles: int = 10_000,
) -> dict[str, Any]:
    """
    Same as run_intelligence_pipeline but also includes country name and region
    for each country key, for dashboard display.
    """
    raw = run_intelligence_pipeline(max_articles=max_articles)
    for code in raw:
        if code == "arcs":
            continue
        meta = COUNTRIES.get(code, {})
        raw[code]["name"] = meta.get("name", code)
        raw[code]["region"] = meta.get("region", "")
    # Expose full pre-generated profiles as countries_context
    raw["countries_context"] = COUNTRY_PROFILES
    return raw
