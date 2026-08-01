"""Full Disclosure mailing list archive client (seclists.org)."""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests

from src.sources.base import SourceRecord

FD_ARCHIVE_BASE = "https://seclists.org/fulldisclosure/"

# Matches one <li> entry in the <ul class="thread"> listing on a monthly
# index page, e.g.:
#   <li><a name="0" href="0">Subject text</a> <em>Author (Jul 02)</em></li>
_THREAD_ENTRY_RE = re.compile(
    r'<li><a name="(?P<id>\d+)" href="(?P<href>\d+)">(?P<subject>.*?)</a>\s*'
    r"<em>(?P<author_date>.*?)</em></li>",
    re.DOTALL,
)


def _canonical_hash(payload: dict) -> str:
    """SHA-256 hex digest of payload as canonical (sorted-key) JSON."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def current_month_url() -> str:
    """Archive URL for the current UTC month, e.g. '.../fulldisclosure/2026/Jul/'."""
    now = datetime.now(timezone.utc)
    return f"{FD_ARCHIVE_BASE}{now.year}/{now.strftime('%b')}/"


class FullDisclosureClient:
    """Fetches Full Disclosure mailing list posts from seclists.org's monthly archives.

    Each SourceRecord's raw_payload preserves the full message page HTML
    plus index-page metadata (subject, author/date) untouched -- precise
    header/body extraction is deferred to the normalizer (Task 5.3), per
    this project's "store raw first, interpret later" pattern, since the
    individual message page's HTML structure has not yet been verified
    against the live site the way the index page's structure has.

    external_id is derived from the message URL (e.g. "2026/Jul/0") rather
    than a Message-ID header, since no Message-ID is reliably visible on
    the rendered message page.
    """

    def __init__(
        self,
        month_urls: list[str] | None = None,
        session: requests.Session | None = None,
    ):
        self._month_urls = month_urls if month_urls is not None else [current_month_url()]
        self._session = session or requests.Session()

    def fetch(self) -> list[SourceRecord]:
        records: list[SourceRecord] = []
        for month_url in self._month_urls:
            records.extend(self._fetch_month(month_url))
        return records

    def _fetch_month(self, month_url: str) -> list[SourceRecord]:
        response = self._session.get(month_url, timeout=30)
        response.raise_for_status()

        records: list[SourceRecord] = []
        for match in _THREAD_ENTRY_RE.finditer(response.text):
            message_url = urljoin(month_url, match.group("href"))
            subject = html.unescape(match.group("subject")).strip()
            author_date = html.unescape(match.group("author_date")).strip()

            message_response = self._session.get(message_url, timeout=30)
            message_response.raise_for_status()

            raw_payload = {
                "url": message_url,
                "subject": subject,
                "author_date": author_date,
                "html": message_response.text,
            }

            records.append(
                SourceRecord(
                    source="full_disclosure",
                    external_id=_external_id_from_url(message_url),
                    raw_payload=raw_payload,
                    payload_hash=_canonical_hash(raw_payload),
                )
            )
        return records


def _external_id_from_url(message_url: str) -> str:
    """e.g. 'https://seclists.org/fulldisclosure/2026/Jul/0' -> '2026/Jul/0'."""
    parts = message_url.rstrip("/").split("/")
    return "/".join(parts[-3:])
