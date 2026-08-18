"""
Cluster - groups similar articles by topic/event using headline similarity.
"""

import re

from .collector import Article


def _normalize_title(title: str, words: int = 6) -> str:
    """First N words, lowercased, for simple grouping."""
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", (title or "").lower())).strip()
    return " ".join(cleaned.split()[:words]) or cleaned


def _headline_words(title: str) -> set[str]:
    """Tokenize headline into set of words (min length 2) for similarity."""
    cleaned = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (title or "").lower())).strip()
    return {w for w in cleaned.split() if len(w) >= 2}


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    """Jaccard similarity between two word sets. Returns 0 if either empty."""
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


class Clusterer:
    """Clusters articles by headline similarity (topic/event)."""

    def __init__(self, min_cluster_size: int = 1, similarity_threshold: float = 0.25):
        self.min_cluster_size = min_cluster_size
        self.similarity_threshold = similarity_threshold

    def cluster(self, articles: list[Article]) -> list[list[Article]]:
        """
        Group articles into clusters by headline similarity (same story, different sources).
        Uses word-set overlap (Jaccard): similar headlines cluster together.
        """
        if not articles:
            return []
        if len(articles) == 1:
            return [articles]

        # Build word sets for each article
        items = [(a, _headline_words(a.title or "")) for a in articles]
        n = len(items)
        assigned = [False] * n
        clusters: list[list[Article]] = []

        for i in range(n):
            if assigned[i]:
                continue
            art_i, words_i = items[i]
            cluster = [art_i]
            assigned[i] = True
            for j in range(i + 1, n):
                if assigned[j]:
                    continue
                art_j, words_j = items[j]
                sim = _jaccard_similarity(words_i, words_j)
                if sim >= self.similarity_threshold:
                    cluster.append(art_j)
                    assigned[j] = True
            clusters.append(cluster)

        return clusters

    def get_representative(self, cluster: list[Article]) -> Article:
        """Pick one article to represent the cluster (e.g. most complete)."""
        return max(cluster, key=lambda a: len(a.content or ""))
