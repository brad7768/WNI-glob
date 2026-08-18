"""
World News Intelligence - News Agent package.
Collects, translates, clusters and summarizes news.
"""

from .collector import REGIONS, Article, Collector
from .translator import Translator
from .cluster import Clusterer
from .summarizer import Summarizer
from .briefing import DailyBrief, DailyBriefingAgent, BriefItem, brief_to_dict
from .pipeline import generate_brief

__all__ = [
    "REGIONS",
    "Article",
    "Collector",
    "Translator",
    "Clusterer",
    "Summarizer",
    "DailyBrief",
    "DailyBriefingAgent",
    "BriefItem",
    "brief_to_dict",
    "generate_brief",
]
