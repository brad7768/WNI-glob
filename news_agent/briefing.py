"""
Daily Global Brief pipeline: collect 500 articles → translate → cluster by region → summarize.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from .collector import REGIONS, Article, Collector
from .translator import Translator
from .cluster import Clusterer
from .summarizer import Summarizer, summarize_country
from .countries import COUNTRY_REGION

logger = logging.getLogger(__name__)


@dataclass
class BriefItem:
    """One summarized story in the brief."""
    headline: str
    summary: str
    source_count: int
    urls: list[str]


@dataclass
class CountrySummary:
    """Per-country summary for the map."""
    name: str
    region: str
    summary: str
    items: list[BriefItem]


@dataclass
class DailyBrief:
    """Daily Global Brief with sections per region and per country (for map)."""
    title: str
    date: str
    generated_at: str
    regions: dict[str, list[BriefItem]]  # region -> list of BriefItem
    countries: dict[str, CountrySummary]  # ISO2 -> CountrySummary


class DailyBriefingAgent:
    """
    Agent that reads up to 500 articles and produces a Daily Global Brief
    with sections: Middle East, Europe, Asia, Americas, Africa.
    """

    def __init__(
        self,
        article_limit: int = 500,
        target_language: str = "en",
        summary_max_length: int = 200,
    ):
        self.article_limit = article_limit
        self.collector = Collector()
        self.translator = Translator(target_language=target_language)
        self.clusterer = Clusterer(min_cluster_size=1)
        self.summarizer = Summarizer(max_length=summary_max_length)

    def run(self) -> DailyBrief:
        """Produce the daily brief from collected articles."""
        # 1. Collect articles (up to article_limit)
        articles = self.collector.collect(limit=self.article_limit)
        logger.info("DailyBriefingAgent.run: collected %s articles.", len(articles))
        if not articles:
            logger.warning("DailyBriefingAgent.run: no articles; returning empty brief.")
            return self._empty_brief()

        # 2. Translate to target language
        articles = self.translator.translate_batch(articles)

        # 3. Group by region
        by_region: dict[str, list[Article]] = defaultdict(list)
        for a in articles:
            if a.region in REGIONS:
                by_region[a.region].append(a)

        # 4. Per region: cluster then summarize each cluster
        regions: dict[str, list[BriefItem]] = {}
        for region in REGIONS:
            region_articles = by_region.get(region, [])
            clusters = self.clusterer.cluster(region_articles)
            items = []
            for cluster in clusters:
                if not cluster:
                    continue
                summary = self.summarizer.summarize_cluster(cluster, context_name=region)
                rep = self.clusterer.get_representative(cluster)
                items.append(
                    BriefItem(
                        headline=rep.title,
                        summary=summary,
                        source_count=len(cluster),
                        urls=[a.url for a in cluster[:5]],
                    )
                )
            regions[region] = items

        # Build per-country summaries from region data (for interactive map)
        countries: dict[str, CountrySummary] = {}
        for iso2, (name, region) in COUNTRY_REGION.items():
            items_list = regions.get(region, [])
            if not items_list:
                summary_text = "No brief items for this region today."
            else:
                summary_text = summarize_country(
                    name,
                    [{"title": it.headline} for it in items_list],
                )
            countries[iso2] = CountrySummary(
                name=name,
                region=region,
                summary=summary_text,
                items=items_list,
            )

        now = datetime.utcnow()
        return DailyBrief(
            title="DAILY GLOBAL BRIEF",
            date=now.strftime("%Y-%m-%d"),
            generated_at=now.isoformat() + "Z",
            regions=regions,
            countries=countries,
        )

    def _empty_brief(self) -> DailyBrief:
        now = datetime.utcnow()
        countries = {
            iso2: CountrySummary(name=name, region=region, summary="No data.", items=[])
            for iso2, (name, region) in COUNTRY_REGION.items()
        }
        return DailyBrief(
            title="DAILY GLOBAL BRIEF",
            date=now.strftime("%Y-%m-%d"),
            generated_at=now.isoformat() + "Z",
            regions={r: [] for r in REGIONS},
            countries=countries,
        )


def brief_to_dict(brief: DailyBrief) -> dict:
    """Serialize DailyBrief for API/JSON."""
    def item_dict(item: BriefItem) -> dict:
        return {
            "headline": item.headline,
            "summary": item.summary,
            "source_count": item.source_count,
            "urls": item.urls,
        }
    return {
        "title": brief.title,
        "date": brief.date,
        "generated_at": brief.generated_at,
        "regions": {
            region: [item_dict(item) for item in items]
            for region, items in brief.regions.items()
        },
        "countries": {
            iso2: {
                "name": c.name,
                "region": c.region,
                "summary": c.summary,
                "items": [item_dict(i) for i in c.items],
            }
            for iso2, c in brief.countries.items()
        },
    }
