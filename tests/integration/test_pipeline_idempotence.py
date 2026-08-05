"""Property test for full pipeline idempotence.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
from hypothesis import given, settings
from hypothesis import strategies as st

from src.db.migration_runner import run_migrations
from src.db.seed import seed_assets
from src.scraper.orchestrator import run_scrape_cycle
from tests.strategies import raw_findings_from_any_source

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

run_migrations(DATABASE_URL)  # once at import time, not per example


class _FixedRecordClient:
    def __init__(self, record):
        self._record = record

    def fetch(self):
        return [self._record]


def _config(lock_id: int):
    from src.config import AppConfig

    return AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=1,
        smtp_username="u",
        smtp_password="p",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=lock_id,
        alert_max_attempts=5,
    )


_lock_id_counter = [10_000]


# Feature: vulnerability-monitor, Property 13: Full pipeline idempotence
@given(raw_findings_from_any_source())
@settings(max_examples=50, deadline=None)
def test_full_pipeline_idempotence(record):
    conn = psycopg.connect(DATABASE_URL)
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM alert_attempts")
            cur.execute("DELETE FROM alert_jobs")
            cur.execute("DELETE FROM match_results")
            cur.execute("DELETE FROM normalized_findings")
            cur.execute("DELETE FROM raw_findings")
            cur.execute("DELETE FROM scrape_runs")
            cur.execute("DELETE FROM asset_aliases")
            cur.execute("DELETE FROM assets")
        conn.commit()
        seed_assets(conn)

        _lock_id_counter[0] += 1
        config = _config(_lock_id_counter[0])
        client = _FixedRecordClient(record)

        run_scrape_cycle(conn, {record["source"]: client}, config)

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM match_results")
            match_count_first = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM alert_jobs")
            alert_count_first = cur.fetchone()[0]
            cur.execute(
                "SELECT last_seen_at FROM raw_findings WHERE source = %s AND external_id = %s",
                (record["source"], record["external_id"]),
            )
            row = cur.fetchone()
            last_seen_first = row[0] if row else None

        run_scrape_cycle(conn, {record["source"]: client}, config)

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM match_results")
            match_count_second = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM alert_jobs")
            alert_count_second = cur.fetchone()[0]
            cur.execute("SELECT last_seen_at FROM raw_findings WHERE source = %s AND external_id = %s", (record["source"], record["external_id"]))
            row = cur.fetchone()
            last_seen_second = row[0] if row else None

        assert match_count_second == match_count_first
        assert alert_count_second == alert_count_first
        if last_seen_first is not None:
            assert last_seen_second >= last_seen_first
    finally:
        conn.close()
