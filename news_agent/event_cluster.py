"""
Event clustering — group similar articles into real-world events.

Uses OpenAI embeddings, cosine similarity, and clustering to produce
event objects that group articles by the same underlying story.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from .collector import Article


@dataclass
class ClusteredEvent:
    """A real-world event grouping multiple articles."""

    event_id: str
    country: str
    headline_summary: str
    articles: list[Article] = field(default_factory=list)


def _get_openai_client():
    """Return OpenAI client if API key is set."""
    try:
        from openai import OpenAI
        return OpenAI()
    except Exception:
        return None


def _get_embedding(text: str, client: Any) -> Optional[list[float]]:
    """Compute embedding for text using OpenAI text-embedding-3-small."""
    if not client or not text or not text.strip():
        return None
    try:
        r = client.embeddings.create(
            model="text-embedding-3-small",
            input=text.strip()[:8000],
        )
        if r.data and len(r.data) > 0:
            return r.data[0].embedding
    except Exception:
        pass
    return None


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two vectors."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(x * x for x in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _cluster_by_similarity(
    articles: list[Article],
    embeddings: list[list[float]],
    threshold: float = 0.75,
) -> list[list[int]]:
    """
    Group article indices by embedding similarity (greedy clustering).
    Returns list of clusters, each cluster = list of article indices.
    """
    n = len(articles)
    if n == 0:
        return []
    if n == 1:
        return [[0]]

    assigned = [False] * n
    clusters: list[list[int]] = []

    for i in range(n):
        if assigned[i]:
            continue
        cluster = [i]
        assigned[i] = True
        emb_i = embeddings[i] if i < len(embeddings) else None
        if not emb_i:
            clusters.append(cluster)
            continue
        for j in range(i + 1, n):
            if assigned[j]:
                continue
            emb_j = embeddings[j] if j < len(embeddings) else None
            if not emb_j:
                continue
            sim = _cosine_similarity(emb_i, emb_j)
            if sim >= threshold:
                cluster.append(j)
                assigned[j] = True
        clusters.append(cluster)

    return clusters


def _text_for_embedding(article: Article) -> str:
    """Concatenate title and content for embedding."""
    return f"{article.title}\n{article.content or ''}".strip()


def cluster_articles_into_events(
    articles: list[Article],
    similarity_threshold: float = 0.75,
    min_cluster_size: int = 1,
) -> list[ClusteredEvent]:
    """
    Compute embeddings, cluster by cosine similarity, produce event objects.
    """
    if not articles:
        return []

    client = _get_openai_client()
    embeddings: list[list[float]] = []

    # Batch embedding (OpenAI allows batch input)
    texts = [_text_for_embedding(a) for a in articles]
    if client:
        try:
            # Process in batches of 100 to avoid token limits
            batch_size = 100
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                batch = [t or "(no text)" for t in batch]
                r = client.embeddings.create(
                    model="text-embedding-3-small",
                    input=batch,
                )
                for obj in sorted(r.data, key=lambda x: x.index):
                    embeddings.append(obj.embedding)
        except Exception:
            pass

    # If we have no embeddings, treat each article as its own event (no grouping)
    if len(embeddings) < len(articles):
        clusters = [[i] for i in range(len(articles))]
    else:
        clusters = _cluster_by_similarity(articles, embeddings, similarity_threshold)
    events: list[ClusteredEvent] = []

    for indices in clusters:
        if len(indices) < min_cluster_size:
            continue
        cluster_articles = [articles[i] for i in indices]
        country = cluster_articles[0].country or ""
        headline = cluster_articles[0].title
        event_id = str(uuid.uuid4())[:8]
        events.append(
            ClusteredEvent(
                event_id=event_id,
                country=country,
                headline_summary=headline,
                articles=cluster_articles,
            )
        )

    return events


def cluster_articles_into_events_fallback(articles: list[Article]) -> list[ClusteredEvent]:
    """One article per event when embeddings are not available."""
    out: list[ClusteredEvent] = []
    for a in articles:
        out.append(
            ClusteredEvent(
                event_id=(a.id or hashlib.sha256((a.url or "").encode()).hexdigest())[:8],
                country=a.country or "",
                headline_summary=a.title or "",
                articles=[a],
            )
        )
    return out
