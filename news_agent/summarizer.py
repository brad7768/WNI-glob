"""
Summarizer - produces short summaries for articles or clusters.
"""

from .collector import Article


def _get_openai_client():
    """Return OpenAI client if API key is set."""
    try:
        from openai import OpenAI
        return OpenAI()
    except Exception:
        return None


def summarize_country(country_name: str, articles: list) -> str:
    """
    Use GPT to produce a short neutral summary from headlines for a country.
    articles: list of dicts with "title" or list of Article.
    """
    titles = []
    for a in articles:
        if hasattr(a, "title"):
            t = getattr(a, "title", None)
        else:
            t = a.get("title") if isinstance(a, dict) else None
        if t:
            titles.append(str(t).strip())
    headlines = "\n".join(titles)[:4000]

    if not headlines:
        return "No headlines available."

    client = _get_openai_client()
    if not client:
        return headlines.split("\n")[0][:300] + ("…" if len(headlines) > 300 else "")

    prompt = f"""
You are a geopolitical intelligence analyst.

Analyze the following news headlines from {country_name}.

Tasks:
1. Identify the real events.
2. Remove propaganda or emotional wording.
3. Produce a short neutral summary.

Headlines:
{headlines}
"""

    try:
        r = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
        )
        return (r.choices[0].message.content or "").strip() or headlines.split("\n")[0][:300]
    except Exception:
        return headlines.split("\n")[0][:300] + "…"


class Summarizer:
    """Summarizes single articles or clusters of articles."""

    def __init__(self, max_length: int = 150):
        self.max_length = max_length

    def summarize_article(self, article: Article) -> str:
        """
        Produce a short summary of one article.
        Override for real summarization (e.g. LLM, extractive).
        """
        text = (article.title + " " + article.content).strip()
        if len(text) <= self.max_length:
            return text
        return text[: self.max_length].rsplit(" ", 1)[0] + "…"

    def summarize_cluster(self, articles: list[Article], context_name: str | None = None) -> str:
        """
        Produce one summary for a cluster of related articles.
        If context_name (e.g. country or region) is set and OpenAI is available, uses GPT.
        """
        if not articles:
            return ""
        if len(articles) == 1:
            return self.summarize_article(articles[0])
        if context_name:
            return summarize_country(context_name, articles)
        return self.summarize_article(articles[0])
