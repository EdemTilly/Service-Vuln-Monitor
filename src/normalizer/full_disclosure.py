"""Full Disclosure-specific normalizer: raw message page -> NormalizedFinding."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any

from src.normalizer.models import NormalizedFinding

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_MONTH_ABBR = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}
_DATE_IN_AUTHOR_RE = re.compile(r"\((\w{3})\s+(\d{1,2})\)\s*$")
_URL_YEAR_MONTH_RE = re.compile(r"/(\d{4})/(\w{3})/\d+$")


def _external_id_from_url(url: str) -> str:
    """e.g. 'https://seclists.org/fulldisclosure/2026/Jul/0' -> '2026/Jul/0'."""
    parts = url.rstrip("/").split("/")
    return "/".join(parts[-3:])


def _strip_html(raw_html: str) -> str:
    """Coarse plain-text extraction: strip every tag, unescape entities,
    collapse whitespace.

    This intentionally does NOT attempt to isolate just the message body
    from surrounding page chrome (nav links, headers) -- the individual
    message page's real HTML structure was never independently verified
    (see FullDisclosureClient's docstring and study-notes section 12), so
    a precise extractor would be guessing at tag/class names. A tag-stripper
    works regardless of the exact markup, at the cost of including some
    site-navigation text alongside the real message body. Revisit once the
    real structure can be verified.
    """
    text = _TAG_RE.sub(" ", raw_html)
    text = html.unescape(text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _parse_published_at(url: str, author_date: str) -> datetime | None:
    """Derives a full date from the URL's year/month (e.g. '.../2026/Jul/0')
    plus the day parsed out of author_date's trailing '(Jul 02)'-style
    fragment -- the archive gives no more precise timestamp than a day."""
    url_match = _URL_YEAR_MONTH_RE.search(url.rstrip("/"))
    if not url_match:
        return None
    year = int(url_match.group(1))
    month = _MONTH_ABBR.get(url_match.group(2))
    if month is None:
        return None

    day_match = _DATE_IN_AUTHOR_RE.search(author_date)
    day = int(day_match.group(2)) if day_match else 1

    try:
        return datetime(year, month, day, tzinfo=timezone.utc)
    except ValueError:
        return None


def normalize_full_disclosure(raw_payload: dict[str, Any]) -> NormalizedFinding:
    """Converts a raw Full Disclosure message record (source='full_disclosure')
    into a NormalizedFinding.

    severity is always 'Unknown' and affected_products is always empty --
    Full Disclosure posts are free-text mailing list messages with no
    structured severity rating or CPE/product data at all.
    """
    return NormalizedFinding(
        source="full_disclosure",
        external_id=_external_id_from_url(raw_payload["url"]),
        title=raw_payload["subject"],
        description=_strip_html(raw_payload["html"]),
        severity="Unknown",
        cvss_score=None,
        published_at=_parse_published_at(raw_payload["url"], raw_payload.get("author_date", "")),
        updated_at=None,
        affected_products=[],
    )
