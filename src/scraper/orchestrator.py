"""Scrape orchestrator: runs each source client and processes its results
through the full pipeline, isolated so one source's failure never stops
the others."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime, timezone

import psycopg

from src.alerts.job_creator import Asset, create_alert_jobs_for_match
from src.config import AppConfig
from src.db.repositories import upsert_match_result, upsert_normalized_finding, upsert_raw_finding
from src.matching.matcher import match_finding
from src.normalizer import NormalizationError, normalize
from src.sources.base import SourceClient, SourceRecord

logger = logging.getLogger(__name__)


def _try_advisory_lock(conn: psycopg.Connection, lock_id: int) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (lock_id,))
        acquired = cur.fetchone()[0]
    conn.commit()
    return acquired


def _release_advisory_lock(conn: psycopg.Connection, lock_id: int) -> None:
    # pg_try_advisory_lock is session-scoped, not transaction-scoped -- it
    # is NOT released on commit, only by an explicit unlock (or the
    # connection closing). Must be called in a finally block.
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
    conn.commit()


def _record_scrape_run(
    conn: psycopg.Connection,
    source: str,
    status: str,
    started_at: datetime,
    finished_at: datetime,
    error_message: str | None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO scrape_runs (source, status, started_at, finished_at, error_message) "
            "VALUES (%s, %s, %s, %s, %s)",
            (source, status, started_at, finished_at, error_message),
        )
    conn.commit()


def _load_asset(conn: psycopg.Connection, asset_id: int) -> Asset:
    with conn.cursor() as cur:
        cur.execute("SELECT id, name, version, owner_email FROM assets WHERE id = %s", (asset_id,))
        row = cur.fetchone()
    return Asset(id=row[0], name=row[1], version=row[2], owner_email=row[3])


def _process_record(conn: psycopg.Connection, record: SourceRecord) -> None:
    """Runs one raw record through storage, normalization, matching, and
    alert-job creation. Two specific failure modes are caught and logged
    rather than propagated, per spec: a record that can't be stored at all
    (skipped entirely) and one that stores but can't be normalized
    (raw finding preserved, nothing further happens for it). Any other
    exception propagates to the caller, which treats it as the whole
    source failing.
    """
    try:
        raw_finding_id = upsert_raw_finding(conn, record)
    except (TypeError, ValueError) as exc:
        logger.warning(
            "skipping record source=%s external_id=%s: JSONB serialization failure: %s",
            record.get("source"),
            record.get("external_id"),
            exc,
        )
        return

    try:
        finding = normalize(record)
    except NormalizationError as exc:
        logger.warning(
            "raw finding preserved but normalization failed for external_id=%s: %s",
            record.get("external_id"),
            exc,
        )
        return

    finding_id = upsert_normalized_finding(conn, raw_finding_id, finding)

    for match in match_finding(conn, finding):
        match_result_id = upsert_match_result(
            conn, finding_id, match.asset_id, match.confidence, match.match_reason
        )
        persisted_match = replace(match, match_result_id=match_result_id)
        asset = _load_asset(conn, match.asset_id)
        create_alert_jobs_for_match(conn, persisted_match, asset, finding)


def _run_source(conn: psycopg.Connection, source_name: str, client: SourceClient) -> tuple[str, str | None]:
    """Fetches and processes every record from one source. Any exception,
    anywhere in this source's pipeline, is caught here and turned into a
    'failed' status rather than propagating -- this is what makes one
    source's failure not stop the others in run_scrape_cycle's loop
    (Property 1: source fault isolation).
    """
    try:
        records = client.fetch()
        for record in records:
            _process_record(conn, record)
        return "succeeded", None
    except Exception as exc:  # noqa: BLE001 -- deliberately broad: isolates this source from the rest
        logger.warning("source %s failed: %s", source_name, exc)
        return "failed", str(exc)


def run_scrape_cycle(
    conn: psycopg.Connection, source_clients: dict[str, SourceClient], config: AppConfig
) -> None:
    """Runs one scrape cycle across all configured source clients, guarded
    by a Postgres advisory lock so only one scraper instance runs at a time
    cluster-wide. If the lock is already held, every source gets a
    'skipped' Scrape_Run and nothing is fetched.
    """
    if not _try_advisory_lock(conn, config.scraper_lock_id):
        now = datetime.now(timezone.utc)
        for source_name in source_clients:
            _record_scrape_run(conn, source_name, "skipped", now, now, "lock_contention")
        return

    try:
        for source_name, client in source_clients.items():
            started_at = datetime.now(timezone.utc)
            status, error_message = _run_source(conn, source_name, client)
            finished_at = datetime.now(timezone.utc)
            _record_scrape_run(conn, source_name, status, started_at, finished_at, error_message)
    finally:
        _release_advisory_lock(conn, config.scraper_lock_id)
