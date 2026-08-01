"""NVD (National Vulnerability Database) CVE REST API v2.0 client."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

import requests

from src.sources.base import SourceRecord

NVD_API_URL = "https://services.nvd.nist.gov/rest/json/cves/2.0"
RESULTS_PER_PAGE = 2000
# NVD rejects modStartDate/modEndDate ranges wider than 120 days, so a long
# gap since the last successful scrape has to be walked in chunks.
MAX_WINDOW_DAYS = 120


def _canonical_hash(payload: dict) -> str:
    """SHA-256 hex digest of payload as canonical (sorted-key) JSON."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _date_windows(since: datetime, until: datetime) -> list[tuple[datetime, datetime]]:
    """Split [since, until] into consecutive chunks no wider than MAX_WINDOW_DAYS."""
    windows = []
    window_start = since
    while window_start < until:
        window_end = min(window_start + timedelta(days=MAX_WINDOW_DAYS), until)
        windows.append((window_start, window_end))
        window_start = window_end
    return windows


class NvdClient:
    """Fetches CVE records from the NVD REST API.

    With since=None, fetches the entire CVE corpus (first run). With since
    set, fetches only CVEs modified on or after that timestamp (incremental
    run), based on the last successful Scrape_Run.finished_at.
    """

    def __init__(self, since: datetime | None = None, session: requests.Session | None = None):
        self._since = since
        self._session = session or requests.Session()

    def fetch(self) -> list[SourceRecord]:
        if self._since is None:
            return self._fetch_window(None, None)

        until = datetime.now(timezone.utc)
        records: list[SourceRecord] = []
        for window_start, window_end in _date_windows(self._since, until):
            records.extend(self._fetch_window(window_start, window_end))
        return records

    def _fetch_window(
        self, mod_start: datetime | None, mod_end: datetime | None
    ) -> list[SourceRecord]:
        records: list[SourceRecord] = []
        start_index = 0

        while True:
            params: dict[str, int | str] = {
                "startIndex": start_index,
                "resultsPerPage": RESULTS_PER_PAGE,
            }
            if mod_start is not None and mod_end is not None:
                params["modStartDate"] = mod_start.isoformat()
                params["modEndDate"] = mod_end.isoformat()

            response = self._session.get(NVD_API_URL, params=params, timeout=30)
            response.raise_for_status()
            page = response.json()

            for item in page.get("vulnerabilities", []):
                cve = item["cve"]
                records.append(
                    SourceRecord(
                        source="nvd",
                        external_id=cve["id"],
                        raw_payload=cve,
                        payload_hash=_canonical_hash(cve),
                    )
                )

            results_per_page = page.get("resultsPerPage", 0)
            total_results = page.get("totalResults", 0)
            start_index += results_per_page
            if results_per_page == 0 or start_index >= total_results:
                break

        return records
