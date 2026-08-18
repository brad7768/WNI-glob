"""
GDELT event ingestion: fetch global events, extract country, event type, article link.

Uses GDELT 1.0 event export files (15-minute TSV). Parses:
- Country: ActionGeo_CountryCode or Actor1CountryCode (ISO 2-letter)
- Event type: EventCode (CAMEO)
- Article link: SOURCEURL

Output is converted to the same Article structure used by the pipeline.
"""

from __future__ import annotations

import hashlib
import io
import logging
import zipfile
from datetime import datetime, timezone
from typing import Optional
from urllib.request import urlopen
from urllib.error import URLError, HTTPError

from .collector import Article
from .countries import COUNTRIES

logger = logging.getLogger(__name__)

# GDELT event export: tab-separated, 58 columns (0-indexed)
# See GDELT Data Format Codebook
COL_GLOBALEVENTID = 0
COL_SQLDATE = 1
COL_ACTOR1_COUNTRY = 6
COL_ACTOR2_COUNTRY = 16
COL_EVENTCODE = 26
COL_ACTIONGEO_COUNTRY = 49
COL_SOURCEURL = 57

# CAMEO event root codes (first 2 digits) -> short label for event type
CAMEO_ROOT_LABELS = {
    "01": "Make statement",
    "02": "Express accord",
    "03": "Appeal",
    "04": "Cooperate",
    "05": "Consult",
    "06": "Diplomatic",
    "07": "Material cooperation",
    "08": "Provide aid",
    "09": "Yield",
    "10": "Investigate",
    "11": "Demand",
    "12": "Disapprove",
    "13": "Reject",
    "14": "Threaten",
    "15": "Protest",
    "16": "Exhibit force",
    "17": "Reduce relations",
    "18": "Assault",
    "19": "Fight",
    "20": "Use unconventional violence",
}

GDELT_EVENTS_BASE = "https://data.gdeltproject.org/events"
# 15-minute file pattern: YYYYMMDDHHMMSS.export.CSV.zip


def _utc_now_15min_slice() -> str:
    """Return current UTC rounded down to 15-minute boundary: YYYYMMDDHHMMSS."""
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    minute = (now.minute // 15) * 15
    base = now.replace(minute=minute, second=0, microsecond=0)
    return base.strftime("%Y%m%d%H%M%S")


def _parse_sqldate(s: str) -> Optional[datetime]:
    """Parse SQLDATE YYYYMMDD to datetime."""
    if not s or len(s) < 8:
        return None
    try:
        return datetime(int(s[:4]), int(s[4:6]), int(s[6:8]), tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _event_code_label(code: str) -> str:
    """Return short label for CAMEO EventCode (4-digit)."""
    if not code or len(code) < 2:
        return "Event"
    root = code[:2]
    return CAMEO_ROOT_LABELS.get(root, f"Event {root}")


def _normalize_country_code(raw: str) -> str:
    """Normalize to 2-letter uppercase; GDELT uses FIPS/ISO."""
    if not raw or not isinstance(raw, str):
        return ""
    raw = raw.strip().upper()[:2]
    return raw if len(raw) == 2 else ""


def fetch_gdelt_events(
    max_events: int = 5000,
    lookback_15min_slots: int = 4,
) -> list[Article]:
    """
    Download GDELT event export(s), parse country, event type, SOURCEURL.
    Returns list of Article (same structure as rest of pipeline).
    """
    seen_urls: set[str] = set()
    articles: list[Article] = []
    ts = _utc_now_15min_slice()

    for slot in range(lookback_15min_slots):
        # Compute timestamp for this slot (each 15 min going back)
        try:
            from datetime import timedelta
            base = datetime.strptime(ts, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
            slot_time = base - timedelta(minutes=15 * slot)
            file_ts = slot_time.strftime("%Y%m%d%H%M%S")
        except Exception:
            continue
        url = f"{GDELT_EVENTS_BASE}/{file_ts}.export.CSV.zip"
        try:
            with urlopen(url, timeout=25) as resp:
                data = resp.read()
        except (URLError, HTTPError, OSError) as e:
            logger.debug("GDELT fetch %s: %s", url, e)
            continue

        try:
            with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                names = zf.namelist()
                if not names:
                    continue
                with zf.open(names[0]) as f:
                    raw = f.read().decode("utf-8", errors="replace")
        except Exception as e:
            logger.debug("GDELT unzip/parse %s: %s", file_ts, e)
            continue

        lines = raw.strip().split("\n")
        for line in lines:
            if len(articles) >= max_events:
                break
            parts = line.split("\t")
            if len(parts) <= COL_SOURCEURL:
                continue
            source_url = (parts[COL_SOURCEURL] or "").strip()
            if not source_url or source_url in seen_urls:
                continue
            seen_urls.add(source_url)

            country = _normalize_country_code(
                parts[COL_ACTIONGEO_COUNTRY] if len(parts) > COL_ACTIONGEO_COUNTRY else ""
            ) or _normalize_country_code(
                parts[COL_ACTOR1_COUNTRY] if len(parts) > COL_ACTOR1_COUNTRY else ""
            )
            event_code = (parts[COL_EVENTCODE] or "").strip() if len(parts) > COL_EVENTCODE else ""
            event_type = _event_code_label(event_code)
            sqldate = parts[COL_SQLDATE] if len(parts) > COL_SQLDATE else ""
            published_at = _parse_sqldate(sqldate)

            region = COUNTRIES.get(country, {}).get("region", "Europe") if country else "Europe"

            title = f"{event_type} — {country or 'Global'}"
            content = f"GDELT event {event_code or 'N/A'}. Country: {country or 'N/A'}."
            aid = hashlib.sha256(source_url.encode()).hexdigest()[:16]

            articles.append(
                Article(
                    id=aid,
                    title=title[:500],
                    url=source_url,
                    source="GDELT",
                    published_at=published_at,
                    content=content[:5000],
                    language="en",
                    region=region,
                    country=country,
                    event_type=event_code or event_type,
                )
            )

        logger.debug("GDELT slot %s: %s events (total %s)", file_ts, len(articles), len(articles))

    logger.info("GDELT fetch: %s events from %s slot(s).", len(articles), lookback_15min_slots)
    return articles
