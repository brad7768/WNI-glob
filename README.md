# WNI-glob — World News Intelligence Dashboard

A **CIA-style global intelligence dashboard** that ingests thousands of news articles, clusters them into events, detects propaganda and geopolitical tension, and visualizes results on an interactive 2D map and 3D globe.

## Features

- **Multi-source ingestion**: NewsAPI, RSS feeds, GDELT API (optional)
- **Scale**: Up to 10,000 articles per day with deduplication and caching
- **Event clustering**: OpenAI embeddings + cosine similarity to group articles into real-world events
- **Propaganda detection**: Bias score (0–100) and detected patterns (emotional manipulation, nationalistic framing, blame narratives)
- **Geopolitical tension score**: 0–100 per country (low / medium / high) from keyword analysis
- **Structured briefings**: Per-country summary, events, tension, and bias flag
- **2D intelligence map**: Leaflet map with tension-based coloring (green / orange / red), tooltips, and event list on click
- **3D globe**: Three.js globe with rotating Earth and tension hotspots; click for summaries

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Frontend                                                                 │
│  dashboard/frontend/index.html (2D map) · globe.html (3D globe)           │
│  Leaflet · Three.js · CSS · vanilla JS                                   │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  API — FastAPI (api/main.py)                                              │
│  /health  /brief  /generate  /intelligence                                 │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  Pipeline (news_agent/pipeline.py)                                        │
│  collect → deduplicate → cluster events → detect propaganda               │
│  → generate summaries → tension score → structured briefing               │
└─────────────────────────────────────────────────────────────────────────┘
                                      │
        ┌─────────────────────────────┼─────────────────────────────┐
        ▼                             ▼                             ▼
┌───────────────┐  ┌─────────────────────┐  ┌─────────────────────────────┐
│ ingestion_    │  │ event_cluster.py     │  │ propaganda_detector.py       │
│ engine.py     │  │ (OpenAI embeddings,  │  │ tension_engine.py            │
│ NewsAPI · RSS │  │  cosine similarity)  │  │ (bias + tension scores)      │
│ GDELT · cache │  └─────────────────────┘  └─────────────────────────────┘
└───────────────┘
```

### Core modules

| Module | Role |
|--------|------|
| `ingestion_engine.py` | Fetches from NewsAPI, RSS, GDELT; deduplicates by URL; normalizes to article schema; caches ingested URLs to avoid repeats |
| `event_cluster.py` | Computes OpenAI embeddings, clusters by cosine similarity, outputs events with `event_id`, `country`, `headline_summary`, `articles` |
| `propaganda_detector.py` | `detect_propaganda(text)` → `bias_score` (0–100), `detected_patterns` |
| `tension_engine.py` | `calculate_tension(text)` → `tension_score` (0–100); 0–30 low, 30–60 medium, 60–100 high |
| `pipeline.py` | Runs full flow; `generate_brief()` (original); `run_intelligence_pipeline()` / `run_intelligence_pipeline_with_metadata()` for new output |
| `collector.py` | Original NewsAPI/RSS collector (unchanged) |
| `summarizer.py` | OpenAI-powered country summaries |

## API endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Service name and status |
| GET | `/health` | Health check |
| GET | `/brief` | Daily Global Brief (region-based; original agent) |
| GET | `/generate` | Per-country brief (collect → group by country → summarize); original behavior |
| GET | `/intelligence?max_articles=2000` | Full intelligence pipeline: per-country `summary`, `events`, `tension_score`, `bias_detected`, `name`, `region` |

### Example: `/intelligence` response shape

```json
{
  "US": {
    "name": "United States",
    "region": "Americas",
    "summary": "...",
    "events": [
      {
        "event_id": "...",
        "country": "US",
        "headline_summary": "...",
        "articles": [...]
      }
    ],
    "tension_score": 25,
    "bias_detected": false
  }
}
```

## How to run locally

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Environment variables (optional but recommended)

- `NEWSAPI_KEY` or `NEWSAPI_API_KEY` — for NewsAPI ingestion
- `OPENAI_API_KEY` — for summarization, event clustering (embeddings), and propaganda detection
- `GDELT_API_KEY` — optional, for GDELT source
- `WNI_CACHE_DIR` — optional; default `.wni_ingestion_cache` under current directory for ingestion cache

### 3. Start the API

```bash
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

API: http://localhost:8000  
Docs: http://localhost:8000/docs

### 4. Open the dashboard

- **2D map**: Open `dashboard/frontend/index.html` in a browser (or serve the folder with any static server). The map uses the `/intelligence` endpoint by default; countries are colored by tension (green / orange / red); hover for tooltips, click for events and summary.
- **3D globe**: Open `dashboard/frontend/globe.html`. The globe rotates and shows tension hotspots; click a marker to see the country summary in the side panel.

If the API is not running, the dashboard will show an error and may fall back to `/generate` for the 2D map.

## Performance

- **Throughput**: Ingestion is designed for up to 10,000 articles per day; use `max_articles` query param on `/intelligence` to cap load.
- **Caching**: Ingested URLs are cached (default 24h) so the same article is not re-processed.
- **Batch processing**: Embeddings and summarization use batch where applicable (e.g. OpenAI batch calls).
- **Deduplication**: All articles are deduplicated by URL before clustering and scoring.

## Code quality

- Modular packages under `news_agent/` with clear responsibilities.
- Typed function signatures and dataclasses where appropriate.
- Comments on non-obvious logic and pipeline stages.
- No removal of existing behavior: original `/brief` and `/generate` remain; new intelligence flow is additive.

## License

Use and modify as needed for your project.
