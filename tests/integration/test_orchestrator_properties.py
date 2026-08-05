"""Property tests for the scrape orchestrator.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import itertools
import os

import psycopg
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.config import AppConfig
from src.db.migration_runner import run_migrations
from src.scraper.orchestrator import run_scrape_cycle

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

_id_counter = itertools.count()


class _FakeSourceClient:
    def __init__(self, records=None, should_raise=False):
        self._records = records or []
        self._should_raise = should_raise

    def fetch(self):
        if self._should_raise:
            raise RuntimeError("simulated fetch failure")
        return self._records


def _nvd_record() -> dict:
    external_id = f"CVE-2099-{next(_id_counter)}"
    return {
        "source": "nvd",
        "external_id": external_id,
        "raw_payload": {"id": external_id, "descriptions": [], "metrics": {}, "configurations": []},
        "payload_hash": "",
    }


def _config(lock_id: int) -> AppConfig:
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


run_migrations(DATABASE_URL)  # once at import time, not per example -- see study-notes


def _fresh_conn() -> psycopg.Connection:
    conn = psycopg.connect(DATABASE_URL)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM alert_attempts")
        cur.execute("DELETE FROM alert_jobs")
        cur.execute("DELETE FROM match_results")
        cur.execute("DELETE FROM normalized_findings")
        cur.execute("DELETE FROM raw_findings")
        cur.execute("DELETE FROM scrape_runs")
    conn.commit()
    return conn


def _source_config():
    """A source's name, whether it fails, and how many records it'd
    produce if it doesn't."""
    return st.tuples(
        st.sampled_from(["src_a", "src_b", "src_c", "src_d"]),
        st.booleans(),  # should_raise
        st.integers(min_value=0, max_value=4),  # record count
    )


# Feature: vulnerability-monitor, Property 1: Source fault isolation
@given(
    st.lists(_source_config(), min_size=1, max_size=4, unique_by=lambda t: t[0])
)
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_source_fault_isolation_property(source_specs):
    conn = _fresh_conn()
    try:
        source_clients = {
            name: _FakeSourceClient(
                records=[_nvd_record() for _ in range(count)], should_raise=should_raise
            )
            for name, should_raise, count in source_specs
        }
        lock_id = next(_id_counter) + 10_000_000

        run_scrape_cycle(conn, source_clients, _config(lock_id))

        for name, should_raise, count in source_specs:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, error_message FROM scrape_runs WHERE source = %s", (name,)
                )
                row = cur.fetchone()
                assert row is not None, f"{name} should always have a Scrape_Run"
                status, error_message = row

                cur.execute("SELECT count(*) FROM raw_findings WHERE source = 'nvd'")

            if should_raise:
                assert status == "failed"
                assert error_message is not None
            else:
                assert status == "succeeded"
    finally:
        conn.close()


# Feature: vulnerability-monitor, Property 14: Advisory lock prevents concurrent scrape data writes
@given(st.lists(_source_config(), min_size=1, max_size=4, unique_by=lambda t: t[0]))
@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_advisory_lock_skips_all_sources_when_held(source_specs):
    conn = _fresh_conn()
    lock_id = next(_id_counter) + 20_000_000
    holder = psycopg.connect(DATABASE_URL)
    try:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (lock_id,))
        holder.commit()

        source_clients = {
            name: _FakeSourceClient(
                records=[_nvd_record() for _ in range(count)], should_raise=should_raise
            )
            for name, should_raise, count in source_specs
        }
        run_scrape_cycle(conn, source_clients, _config(lock_id))

        for name, _should_raise, _count in source_specs:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, error_message FROM scrape_runs WHERE source = %s", (name,)
                )
                status, error_message = cur.fetchone()
            assert status == "skipped"
            assert error_message == "lock_contention"

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM raw_findings")
            assert cur.fetchone()[0] == 0
    finally:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (lock_id,))
        holder.commit()
        holder.close()
        conn.close()
