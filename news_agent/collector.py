"""
News collector - fetches articles from configured sources.
"""

import hashlib
import logging
import os
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

# Regions for Daily Global Brief
REGIONS = ("Middle East", "Europe", "Asia", "Americas", "Africa")

logger = logging.getLogger(__name__)


@dataclass
class Article:
    """Single news article."""

    id: str
    title: str
    url: str
    source: str
    published_at: Optional[datetime]
    content: str
    language: str = "en"
    region: str = "Europe"  # One of REGIONS
    country: str = ""  # ISO2 code when collected per country
    event_type: str = ""  # Optional; e.g. GDELT CAMEO event code or label


def _get_newsapi_key() -> Optional[str]:
    """API key from env (NEWSAPI_KEY or NEWSAPI_API_KEY)."""
    return os.environ.get("NEWSAPI_KEY") or os.environ.get("NEWSAPI_API_KEY") or None


NEWSAPI_TOP_HEADLINES_COUNTRIES = {
    "ae", "ar", "at", "au", "be", "bg", "br", "ca", "ch", "cn", "co", "cu", "cz", "de", "eg", "fr",
    "gb", "gr", "hk", "hu", "id", "ie", "il", "in", "it", "jp", "kr", "lt", "lv", "ma", "mx", "my",
    "ng", "nl", "no", "nz", "ph", "pl", "pt", "ro", "rs", "ru", "sa", "se", "sg", "si", "sk", "th",
    "tr", "tw", "ua", "us", "ve", "za",
}


def _fetch_newsapi_articles(limit_per_country: int = 50) -> list[Article]:
    """Fetch articles from NewsAPI (top-headlines where supported, else everything). Returns list[Article]."""
    api_key = _get_newsapi_key()
    if not api_key:
        return []
    try:
        import requests
    except ImportError:
        return []
    from news_agent.countries import COUNTRIES

    articles: list[Article] = []
    seen_urls: set[str] = set()
    for code, meta in list(COUNTRIES.items())[:60]:
        country_name = meta["name"]
        region = meta.get("region", "Europe")
        country_lower = (code or "").lower()
        use_top = country_lower in NEWSAPI_TOP_HEADLINES_COUNTRIES
        if use_top:
            url = (
                "https://newsapi.org/v2/top-headlines?"
                f"country={country_lower}&pageSize={min(limit_per_country, 100)}&language=en&apiKey={api_key}"
            )
        else:
            url = (
                "https://newsapi.org/v2/everything?"
                f"q={country_name}&pageSize={min(limit_per_country, 50)}&language=en&sortBy=publishedAt&apiKey={api_key}"
            )
        try:
            r = requests.get(url, timeout=15)
            if not r.ok:
                continue
            data = r.json()
            for a in data.get("articles") or []:
                if not a or not isinstance(a, dict):
                    continue
                article_url = (a.get("url") or "").strip()
                if not article_url or article_url in seen_urls:
                    continue
                seen_urls.add(article_url)
                title = (a.get("title") or "").strip() or "(No title)"
                content = (a.get("content") or a.get("description") or "").strip() or title
                src = a.get("source") or {}
                source_name = src.get("name", "Unknown") if isinstance(src, dict) else "Unknown"
                published_at = None
                if a.get("publishedAt"):
                    try:
                        published_at = datetime.fromisoformat(a["publishedAt"].replace("Z", "+00:00"))
                    except Exception:
                        pass
                aid = hashlib.sha256(article_url.encode()).hexdigest()[:16]
                articles.append(
                    Article(
                        id=aid,
                        title=title[:500],
                        url=article_url,
                        source=source_name,
                        published_at=published_at,
                        content=content[:5000],
                        language="en",
                        region=region,
                        country=code,
                    )
                )
        except Exception as e:
            logger.debug("NewsAPI request failed for %s: %s", country_name, e)
    logger.info("NewsAPI: fetched %s articles.", len(articles))
    return articles


def _merge_and_dedupe_articles(newsapi_articles: list[Article], gdelt_articles: list[Article]) -> list[Article]:
    """Merge two article lists and deduplicate by URL. NewsAPI first, then GDELT."""
    seen: set[str] = set()
    out: list[Article] = []
    for a in newsapi_articles + gdelt_articles:
        u = (a.url or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(a)
    return out


def collect_articles() -> list[Article]:
    """
    Merge results from NewsAPI + GDELT. Deduplicate by URL.
    Returns single combined list[Article] for pipeline. Falls back to RSS then mock if combined list is empty.
    """
    newsapi_articles = _fetch_newsapi_articles(limit_per_country=50)
    gdelt_articles: list[Article] = []
    try:
        from news_agent.gdelt_collector import collect_gdelt_articles
        gdelt_articles = collect_gdelt_articles(max_articles=5000, lookback_15min_slots=8)
    except Exception as e:
        logger.warning("GDELT collector failed: %s", e)
    combined = _merge_and_dedupe_articles(newsapi_articles, gdelt_articles)
    logger.info("collect_articles: NewsAPI=%s GDELT=%s combined=%s", len(newsapi_articles), len(gdelt_articles), len(combined))
    if combined:
        return combined
    logger.warning("NewsAPI + GDELT returned 0 articles; falling back to RSS then mock.")
    return _collect_articles_rss_fallback()


def _collect_articles_rss_fallback() -> list[Article]:
    """Fallback: use Collector RSS then mock so pipeline always has data. Do not call collect_articles() again."""
    collector = Collector()
    try:
        articles = collector._collect_rss(limit=200)
    except Exception as e:
        logger.debug("RSS fallback failed: %s; using mock.", e)
        articles = []
    if not articles:
        articles = collector._collect_mock(limit=200)
    logger.info("RSS/mock fallback: collected %s articles.", len(articles))
    return articles


class Collector:
    """Collects news from various sources (RSS, NewsAPI, etc.)."""

    def __init__(self, sources: Optional[list[str]] = None):
        self.sources = sources or []

    def add_source(self, source: str) -> None:
        """Add a news source URL or identifier."""
        if source not in self.sources:
            self.sources.append(source)

    def collect(self, limit: int = 50) -> list[Article]:
        """
        Fetch articles: GDELT events first, then RSS, then mock.
        """
        articles = collect_articles()
        if articles:
            return articles[:limit]
        try:
            return self._collect_rss(limit)
        except Exception:
            return self._collect_mock(limit)

    def _collect_rss(self, limit: int) -> list[Article]:
        """Fetch from RSS feeds when feedparser and sources are available."""
        try:
            import feedparser
        except ImportError:
            return self._collect_mock(limit)

        articles: list[Article] = []
        seen = set()
        # Default regional RSS feeds (can be overridden via add_source)
        feeds_by_region = getattr(self, "feeds_by_region", None) or _default_feeds()
        if self.sources:
            # Flat list: assign region by round-robin
            regions = list(REGIONS)
            for i, url in enumerate(self.sources):
                region = regions[i % len(regions)]
                feeds_by_region.setdefault(region, []).append(url)

        for region, feeds in feeds_by_region.items():
            for feed_url in feeds:
                if len(articles) >= limit:
                    return articles[:limit]
                try:
                    parsed = feedparser.parse(feed_url)
                    for e in parsed.get("entries", [])[:50]:
                        if len(articles) >= limit:
                            break
                        link = e.get("link", "")
                        if not link or link in seen:
                            continue
                        seen.add(link)
                        title = e.get("title", "")[:500]
                        summary = e.get("summary", e.get("description", ""))[:2000]
                        content = _strip_html(summary) or title
                        aid = hashlib.sha256(link.encode()).hexdigest()[:16]
                        pub = None
                        if e.get("published_parsed"):
                            try:
                                from time import mktime
                                pub = datetime.fromtimestamp(mktime(e.published_parsed))
                            except Exception:
                                pass
                        # Assign a default country for this region so pipeline can group by country
                        country_code = _region_to_default_country(region)
                        articles.append(
                            Article(
                                id=aid,
                                title=title,
                                url=link,
                                source=parsed.feed.get("title", feed_url),
                                published_at=pub,
                                content=content,
                                language="en",
                                region=region,
                                country=country_code,
                            )
                        )
                except Exception:
                    continue
        return articles[:limit] if articles else self._collect_mock(limit)

    def _collect_mock(self, limit: int) -> list[Article]:
        """Generate mock articles for development (500 articles, all regions)."""
        regions = list(REGIONS)
        region_to_country = {
            "Americas": "US", "Europe": "GB", "Asia": "CN", "Middle East": "SA", "Africa": "ZA",
        }
        templates = [
            ("Policy shift in {region} as leaders meet.", "Leaders convened to discuss new policies."),
            ("Economic indicators show growth in {region}.", "Markets react to regional data."),
            ("Climate summit highlights {region} commitments.", "Delegates agree on framework."),
            ("Security talks focus on {region} stability.", "Officials stress cooperation."),
            ("Tech sector expands across {region}.", "Investments and jobs rise."),
            ("Health initiative launched in {region}.", "Funding announced for programs."),
            ("Cultural exchange program in {region}.", "Arts and education in focus."),
            ("Infrastructure project approved in {region}.", "Construction to begin next year."),
        ]
        articles = []
        base = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        for i in range(limit):
            region = regions[i % len(regions)]
            t_title, t_content = random.choice(templates)
            title = t_title.format(region=region)
            content = t_content + " " + f"Story index {i + 1}. Details follow."
            url = f"https://example.com/news/{region.lower().replace(' ', '-')}/{i}"
            aid = hashlib.sha256(url.encode()).hexdigest()[:16]
            pub = base - timedelta(hours=random.randint(0, 24))
            articles.append(
                Article(
                    id=aid,
                    title=title,
                    url=url,
                    source=f"Mock News {region}",
                    published_at=pub,
                    content=content,
                    language="en",
                    region=region,
                    country=region_to_country.get(region, "US"),
                )
            )
        return articles


def _region_to_default_country(region: str) -> str:
    """Return one ISO2 code per region for RSS articles that have no country."""
    defaults = {"Americas": "US", "Europe": "GB", "Asia": "CN", "Middle East": "SA", "Africa": "ZA"}
    return defaults.get(region, "US")


def _default_feeds() -> dict:
    """Default RSS feeds per region for daily brief."""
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
            "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml",
        ],
        "Americas": [
            "https://feeds.bbci.co.uk/news/world/us_and_canada/rss.xml",
            "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml",
        ],
        "Africa": [
            "https://feeds.bbci.co.uk/news/world/africa/rss.xml",
        ],
    }


def _strip_html(text: str) -> str:
    import re
    return re.sub(r"<[^>]+>", " ", text).strip()
