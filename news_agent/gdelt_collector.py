"""
GDELT collector: fetch articles from GDELT API and normalize to pipeline format.

Normalized format matches collect_articles():
  country (ISO2), title, url, source, date (published_at)
Returns list of Article for merging with NewsAPI in collector.py.
"""

from __future__ import annotations

import logging

from .collector import Article

logger = logging.getLogger(__name__)


def collect_gdelt_articles(
    max_articles: int = 5000,
    lookback_15min_slots: int = 8,
) -> list[Article]:
    """
    Fetch articles from GDELT (event export API).
    Normalize to pipeline format: country, title, url, source, date.
    Returns list of Article compatible with collect_articles().
    """
    try:
        from news_agent.gdelt_client import fetch_gdelt_events
        articles = fetch_gdelt_events(max_events=max_articles, lookback_15min_slots=lookback_15min_slots)
        logger.info("GDELT collector: fetched %s articles.", len(articles))
        return articles
    except Exception as e:
        logger.warning("GDELT collector failed: %s", e)
        return []
