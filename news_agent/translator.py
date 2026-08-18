"""
Translator - normalizes article language (e.g. to English).
"""

from .collector import Article


class Translator:
    """Translates news articles to a target language."""

    def __init__(self, target_language: str = "en"):
        self.target_language = target_language

    def translate(self, article: Article) -> Article:
        """
        Translate article content and title to target language.
        Override for real translation API (e.g. DeepL, Google).
        """
        if article.language == self.target_language:
            return article
        # Placeholder: return as-is; implement translation here
        return article

    def translate_batch(self, articles: list[Article]) -> list[Article]:
        """Translate multiple articles."""
        return [self.translate(a) for a in articles]
