"""Integration tests for the scrape orchestrator: run_scrape_cycle().

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
import pytest

from src.config import AppConfig
from src.db.migration_runner import run_migrations
from src.db.seed import seed_assets
from src.scraper.orchestrator import run_scrape_cycle

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


class _FakeSourceClient:
    def __init__(self, records=None, should_raise=False):
        self._records = records or []
        self._should_raise = should_raise

    def fetch(self):
        if self._should_raise:
            raise RuntimeError("simulated fetch failure")
        return self._records


def _nvd_record(external_id: str, cpe: str) -> dict:
    return {
        "source": "nvd",
        "external_id": external_id,
        "raw_payload": {
            "id": external_id,
            "descriptions": [{"lang": "en", "value": "A test vulnerability"}],
            "metrics": {
                "cvssMetricV31": [
                    {"type": "Primary", "cvssData": {"baseScore": 8.0, "baseSeverity": "HIGH"}}
                ]
            },
            "configurations": [
                {"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": cpe, "versionEndExcluding": "9.9.9"}]}]}
            ],
        },
        "payload_hash": "",
    }


def _config() -> AppConfig:
    return AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=1,
        smtp_username="u",
        smtp_password="p",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=424242,
        alert_max_attempts=5,
    )


@pytest.fixture
def conn():
    run_migrations(DATABASE_URL)
    connection = psycopg.connect(DATABASE_URL)
    with connection.cursor() as cur:
        cur.execute("DELETE FROM alert_attempts")
        cur.execute("DELETE FROM alert_jobs")
        cur.execute("DELETE FROM match_results")
        cur.execute("DELETE FROM normalized_findings")
        cur.execute("DELETE FROM raw_findings")
        cur.execute("DELETE FROM scrape_runs")
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    connection.commit()
    seed_assets(connection)
    yield connection
    connection.close()


def test_successful_cycle_produces_full_pipeline_output(conn):
    nginx_cpe = "cpe:2.3:a:igor_sysoev:nginx:*:*:*:*:*:*:*:*"
    client = _FakeSourceClient(records=[_nvd_record("CVE-2099-1000", nginx_cpe)])

    run_scrape_cycle(conn, {"nvd": client}, _config())

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM raw_findings WHERE external_id = 'CVE-2099-1000'")
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM normalized_findings WHERE external_id = 'CVE-2099-1000'")
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM match_results")
        assert cur.fetchone()[0] >= 1
        cur.execute("SELECT count(*) FROM alert_jobs")
        assert cur.fetchone()[0] >= 1
        cur.execute("SELECT status FROM scrape_runs WHERE source = 'nvd'")
        assert cur.fetchone()[0] == "succeeded"


def test_source_fault_isolation(conn):
    failing = _FakeSourceClient(should_raise=True)
    succeeding = _FakeSourceClient(
        records=[_nvd_record("CVE-2099-2000", "cpe:2.3:a:openssl:openssl:*:*:*:*:*:*:*:*")]
    )

    run_scrape_cycle(conn, {"exploitdb": failing, "nvd": succeeding}, _config())

    with conn.cursor() as cur:
        cur.execute("SELECT status, error_message FROM scrape_runs WHERE source = 'exploitdb'")
        status, error_message = cur.fetchone()
        assert status == "failed"
        assert "simulated fetch failure" in error_message

        cur.execute("SELECT count(*) FROM raw_findings WHERE source = 'exploitdb'")
        assert cur.fetchone()[0] == 0

        cur.execute("SELECT status FROM scrape_runs WHERE source = 'nvd'")
        assert cur.fetchone()[0] == "succeeded"
        cur.execute("SELECT count(*) FROM raw_findings WHERE external_id = 'CVE-2099-2000'")
        assert cur.fetchone()[0] == 1


def test_lock_contention_skips_every_source(conn):
    holder = psycopg.connect(DATABASE_URL)
    with holder.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (_config().scraper_lock_id,))
    holder.commit()

    try:
        client = _FakeSourceClient(records=[_nvd_record("CVE-2099-3000", "cpe:2.3:a:openssl:openssl:*:*:*:*:*:*:*:*")])
        run_scrape_cycle(conn, {"nvd": client}, _config())

        with conn.cursor() as cur:
            cur.execute("SELECT status, error_message FROM scrape_runs WHERE source = 'nvd'")
            status, error_message = cur.fetchone()
            assert status == "skipped"
            assert error_message == "lock_contention"
            cur.execute("SELECT count(*) FROM raw_findings")
            assert cur.fetchone()[0] == 0
    finally:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (_config().scraper_lock_id,))
        holder.commit()
        holder.close()


def test_lock_is_released_after_cycle_completes(conn):
    client = _FakeSourceClient(records=[])
    run_scrape_cycle(conn, {"nvd": client}, _config())

    # If the lock weren't released, this second cycle would be skipped too.
    run_scrape_cycle(conn, {"nvd": client}, _config())

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM scrape_runs WHERE source = 'nvd' AND status = 'skipped'")
        assert cur.fetchone()[0] == 0


def test_normalization_failure_preserves_raw_finding_but_skips_rest(conn):
    # "full_disclosure" has no registered normalizer input matching this
    # malformed raw_payload shape (missing required keys) -> NormalizationError.
    bad_record = {
        "source": "full_disclosure",
        "external_id": "2026/Jan/999",
        "raw_payload": {},  # missing required 'url'/'subject' keys
        "payload_hash": "",
    }
    client = _FakeSourceClient(records=[bad_record])

    run_scrape_cycle(conn, {"full_disclosure": client}, _config())

    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM raw_findings WHERE source = 'full_disclosure' AND external_id = '2026/Jan/999'"
        )
        assert cur.fetchone()[0] == 1  # raw finding preserved
        cur.execute("SELECT count(*) FROM normalized_findings WHERE source = 'full_disclosure'")
        assert cur.fetchone()[0] == 0  # but not normalized
        cur.execute("SELECT status FROM scrape_runs WHERE source = 'full_disclosure'")
        assert cur.fetchone()[0] == "succeeded"  # per-record failure doesn't fail the source
