"""
Ingestion Engine — high-throughput multi-source news ingestion.

Capabilities:
- Ingest up to 10,000 articles per day
- Multiple sources: NewsAPI, RSS feeds, GDELT API
- Deduplicate by URL
- Normalize metadata to a common article schema
- Caching to prevent repeated ingestion of the same articles
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

# Reuse Article from collector for compatibility; schema matches spec
from .collector import Article
from .countries import COUNTRIES

# --- Constants ---
MAX_ARTICLES_PER_DAY = 10_000
CACHE_DIR_ENV = "WNI_CACHE_DIR"
DEFAULT_CACHE_DIR = ".wni_ingestion_cache"
CACHE_TTL_HOURS = 24


@dataclass
class NormalizedArticle:
    """Normalized article schema for ingestion output."""

    title: str
    content: str
    country: str
    source: str
    published_at: Optional[datetime]
    url: str
    id: str = ""

    def to_article(self, region: str = "Europe", language: str = "en") -> Article:
        """Convert to collector.Article for pipeline compatibility."""
        aid = self.id or hashlib.sha256(self.url.encode()).hexdigest()[:16]
        return Article(
            id=aid,
            title=self.title[:500],
            url=self.url,
            source=self.source,
            published_at=self.published_at,
            content=self.content[:5000],
            language=language,
            region=region,
            country=self.country or "",
        )


# --- Cache: prevent re-ingesting same URL within TTL ---


def _get_cache_path() -> Path:
    base = os.environ.get(CACHE_DIR_ENV) or Path.cwd()
    return Path(base) / DEFAULT_CACHE_DIR


def _cache_file() -> Path:
    return _get_cache_path() / "ingested_urls.json"


def _load_cached_urls() -> dict[str, float]:
    """Load { url: timestamp } of recently ingested URLs."""
    path = _cache_file()
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {k: float(v) for k, v in data.items()}
    except Exception:
        return {}


def _save_cached_urls(urls_ts: dict[str, float]) -> None:
    path = _cache_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Prune entries older than TTL to avoid unbounded growth
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=CACHE_TTL_HOURS)).timestamp()
    pruned = {k: v for k, v in urls_ts.items() if v >= cutoff}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pruned, f, indent=0)


def _is_cached(url: str) -> bool:
    cached = _load_cached_urls()
    ts = cached.get(url)
    if ts is None:
        return False
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=CACHE_TTL_HOURS)).timestamp()
    return ts >= cutoff


def _mark_cached(urls: list[str]) -> None:
    now = datetime.now(timezone.utc).timestamp()
    cached = _load_cached_urls()
    for u in urls:
        cached[u] = now
    _save_cached_urls(cached)


# --- Normalization ---


def _normalize_datetime(d: Any) -> Optional[datetime]:
    if d is None:
        return None
    if isinstance(d, datetime):
        return d
    if isinstance(d, str):
        try:
            return datetime.fromisoformat(d.replace("Z", "+00:00"))
        except Exception:
            pass
    return None


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


def _normalize_content(raw: str, title: str, max_len: int = 5000) -> str:
    s = (raw or "").strip() or title or ""
    s = _strip_html(s)
    return s[:max_len] if s else ""


# --- Source 1: NewsAPI ---


def _get_newsapi_key() -> Optional[str]:
    return os.environ.get("NEWSAPI_KEY") or os.environ.get("NEWSAPI_API_KEY")


def _fetch_newsapi(api_key: str, limit_per_country: int = 100) -> list[NormalizedArticle]:
    try:
        import requests
    except ImportError:
        return []

    articles: list[NormalizedArticle] = []
    # Batch: cap countries to stay within rate limits and avoid timeout
    for code, meta in list(COUNTRIES.items())[:50]:
        name = meta.get("name", "")
        if not name:
            continue
        url = (
            "https://newsapi.org/v2/everything?"
            f"q={name}&"
            f"pageSize={min(limit_per_country, 100)}&"
            "sortBy=publishedAt&"
            f"apiKey={api_key}"
        )
        try:
            r = requests.get(url, timeout=15)
            r.raise_for_status()
            data = r.json()
            for a in data.get("articles", []):
                article_url = (a.get("url") or "").strip()
                if not article_url:
                    continue
                title = (a.get("title") or "").strip() or "(No title)"
                raw_content = a.get("content") or a.get("description") or ""
                content = _normalize_content(raw_content, title)
                src = a.get("source") or {}
                source_name = src.get("name", "Unknown") if isinstance(src, dict) else "Unknown"
                published_at = _normalize_datetime(a.get("publishedAt"))
                aid = hashlib.sha256(article_url.encode()).hexdigest()[:16]
                articles.append(
                    NormalizedArticle(
                        title=title[:500],
                        content=content,
                        country=code,
                        source=source_name,
                        published_at=published_at,
                        url=article_url,
                        id=aid,
                    )
                )
        except Exception:
            continue
    return articles


# --- Source 2: RSS feeds ---


def _default_rss_feeds() -> dict[str, list[str]]:
    return {
        "Middle East": [
            "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml",
            "https://www.aljazeera.com/xml/rss/all.xml",
        ],
        "Europe": [
            "https://feeds.bbci.co.uk/news/world/europe/rss.xml",
            "https://www.euronews.com/rss?format=mrss",
        ],
        "Asia": [
            "https://feeds.bbci.co.uk/news/world/asia/rss.xml",
        ],
        "Americas": [
            "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
            "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml",
        ],
        "Africa": [
            "https://feeds.bbci.co.uk/news/world/africa/rss.xml",
        ],
    }


def _region_to_country_codes(region: str) -> list[str]:
    from .countries import COUNTRY_REGION
    return [code for code, (_, r) in COUNTRY_REGION.items() if r == region]


def _fetch_rss(limit: int = 3000) -> list[NormalizedArticle]:
    try:
        import feedparser
    except ImportError:
        return []

    articles: list[NormalizedArticle] = []
    feeds = _default_rss_feeds()
    for region, urls in feeds.items():
        countries = _region_to_country_codes(region)
        country = countries[0] if countries else ""
        for feed_url in urls:
            if len(articles) >= limit:
                break
            try:
                parsed = feedparser.parse(feed_url)
                for e in parsed.get("entries", [])[:200]:
                    link = (e.get("link") or "").strip()
                    if not link:
                        continue
                    title = (e.get("title") or "").strip() or "(No title)"
                    summary = e.get("summary") or e.get("description") or ""
                    content = _normalize_content(summary, title)
                    pub = None
                    if e.get("published_parsed"):
                        try:
                            from time import mktime
                            pub = datetime.fromtimestamp(mktime(e.published_parsed), tz=timezone.utc)
                        except Exception:
                            pass
                    source = (parsed.feed.get("title") or feed_url)[:200]
                    aid = hashlib.sha256(link.encode()).hexdigest()[:16]
                    articles.append(
                        NormalizedArticle(
                            title=title[:500],
                            content=content,
                            country=country,
                            source=source,
                            published_at=pub,
                            url=link,
                            id=aid,
                        )
                    )
            except Exception:
                continue
    return articles


# --- Source 3: GDELT events ---
# Global events from GDELT 1.0 export (country, event type, article link).


def _fetch_gdelt(limit: int = 2000) -> list[NormalizedArticle]:
    """Fetch GDELT events (country, event type, SOURCEURL) and return as NormalizedArticle list."""
    try:
        from news_agent.gdelt_client import fetch_gdelt_events
        events = fetch_gdelt_events(max_events=limit, lookback_15min_slots=12)
        out: list[NormalizedArticle] = []
        for a in events:
            out.append(
                NormalizedArticle(
                    title=a.title[:500],
                    content=a.content or "",
                    country=a.country or "",
                    source=a.source or "GDELT",
                    published_at=a.published_at,
                    url=a.url,
                    id=a.id,
                )
            )
        return out
    except Exception:
        return []


# --- Deduplication ---


def _deduplicate_by_url(items: list[NormalizedArticle]) -> list[NormalizedArticle]:
    seen: set[str] = set()
    out: list[NormalizedArticle] = []
    for a in items:
        u = (a.url or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(a)
    return out


# --- Public API ---


def ingest_articles(
    max_articles: int = MAX_ARTICLES_PER_DAY,
    use_cache: bool = True,
    sources: Optional[list[str]] = None,
) -> list[Article]:
    """
    Ingest from GDELT (global events), then RSS; deduplicate; normalize; apply cache.
    Returns list of collector.Article for pipeline use.
    """
    if sources is None:
        sources = ["gdelt", "rss"]

    raw: list[NormalizedArticle] = []
    per_source = max_articles // 2

    if "gdelt" in sources:
        raw.extend(_fetch_gdelt(limit=per_source))

    if "rss" in sources:
        raw.extend(_fetch_rss(limit=per_source))

    if "gdelt" in sources:
        raw.extend(_fetch_gdelt(limit=per_source))

    # Deduplicate by URL
    raw = _deduplicate_by_url(raw)

    # Apply cache: skip URLs we've seen recently
    if use_cache:
        cached = _load_cached_urls()
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=CACHE_TTL_HOURS)).timestamp()
        raw = [a for a in raw if cached.get(a.url, 0) < cutoff]

    # Cap total
    raw = raw[:max_articles]

    # Mark as cached for next run
    if use_cache and raw:
        _mark_cached([a.url for a in raw])

    # Convert to Article and assign region from country
    result: list[Article] = []
    for a in raw:
        region = COUNTRIES.get(a.country, {}).get("region", "Europe")
        result.append(a.to_article(region=region))
    return result
