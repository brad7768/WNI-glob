"""
World News Intelligence - API entrypoint.

Endpoints:
  /           - health
  /health     - health
  /brief      - Daily Global Brief (original, region-based)
  /generate   - Per-country brief: { "US": { "name", "summary", "items" }, ... }
  /intelligence - Full intelligence briefing (tension, events, propaganda, summaries)
"""

import logging
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

from news_agent import DailyBriefingAgent, brief_to_dict
from news_agent.pipeline import generate_brief, run_intelligence_pipeline_with_metadata

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="World News Intelligence",
    description="API for news collection, translation, clustering, summarization, and intelligence briefing.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Single agent instance; run daily or on demand
_briefing_agent = DailyBriefingAgent(article_limit=500)


@app.get("/")
def root():
    """Health check."""
    return {"service": "world-news-intelligence", "status": "ok"}


@app.get("/health")
def health():
    """Health endpoint."""
    return {"status": "healthy"}


@app.get("/brief")
def get_daily_brief():
    """
    Produce the Daily Global Brief from up to 500 articles.
    Sections: Middle East, Europe, Asia, Americas, Africa.
    """
    brief = _briefing_agent.run()
    return brief_to_dict(brief)


@app.get("/generate")
def generate():
    """
    Generate brief per country (collect → group by country → summarize).
    Returns structured JSON: { "US": { "name", "summary", "items" }, ... } for every country.
    Never returns empty {}; countries with no articles have summary and empty items.
    """
    brief = generate_brief()
    if not brief:
        logger.warning("/generate: brief empty; pipeline should have populated all countries.")
    return brief


@app.get("/intelligence")
def get_intelligence_brief(
    max_articles: int = Query(2000, ge=1, le=10_000, description="Max articles to ingest"),
):
    """
    Full intelligence pipeline: collect → deduplicate → cluster events
    → detect propaganda → summarize → tension score.
    Returns per-country: summary, events, tension_score (0-100), bias_detected, name, region.
    """
    data = run_intelligence_pipeline_with_metadata(max_articles=max_articles)
    return data


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
