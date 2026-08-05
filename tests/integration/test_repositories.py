"""Integration tests for upsert_normalized_finding, upsert_match_result, and
insert_alert_job.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
import pytest

from src.db.migration_runner import run_migrations
from src.db.repositories import (
    insert_alert_job,
    upsert_match_result,
    upsert_normalized_finding,
    upsert_raw_finding,
)
from src.normalizer.models import NormalizedFinding

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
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
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    connection.commit()
    yield connection
    connection.close()


def _insert_raw_finding(conn) -> int:
    return upsert_raw_finding(
        conn,
        {
            "source": "nvd",
            "external_id": "CVE-2026-0001",
            "raw_payload": {"id": "CVE-2026-0001"},
            "payload_hash": "",
        },
    )


def _insert_asset(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES ('test-nginx', 'nginx', 'nginx', '1.24.0', 'owner@example.com', 'prod', 'high')
            RETURNING id
            """
        )
        asset_id = cur.fetchone()[0]
    conn.commit()
    return asset_id


def _sample_finding() -> NormalizedFinding:
    return NormalizedFinding(
        source="nvd",
        external_id="CVE-2026-0001",
        title="Sample finding",
        description="A sample description",
        severity="High",
        cvss_score=Decimal("7.5"),
        published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=None,
    )


def test_upsert_normalized_finding_is_idempotent(conn):
    raw_finding_id = _insert_raw_finding(conn)
    finding = _sample_finding()

    first_id = upsert_normalized_finding(conn, raw_finding_id, finding)
    second_id = upsert_normalized_finding(conn, raw_finding_id, finding)

    assert first_id == second_id
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM normalized_findings WHERE source = %s AND external_id = %s",
            (finding.source, finding.external_id),
        )
        assert cur.fetchone()[0] == 1


def test_upsert_normalized_finding_updates_mutable_fields(conn):
    raw_finding_id = _insert_raw_finding(conn)
    finding = _sample_finding()
    upsert_normalized_finding(conn, raw_finding_id, finding)

    revised = NormalizedFinding(**{**finding.__dict__, "severity": "Critical", "title": "Revised title"})
    upsert_normalized_finding(conn, raw_finding_id, revised)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT title, severity FROM normalized_findings WHERE source = %s AND external_id = %s",
            (finding.source, finding.external_id),
        )
        title, severity = cur.fetchone()
    assert title == "Revised title"
    assert severity == "Critical"


def test_upsert_match_result_is_idempotent(conn):
    raw_finding_id = _insert_raw_finding(conn)
    finding_id = upsert_normalized_finding(conn, raw_finding_id, _sample_finding())
    asset_id = _insert_asset(conn)

    first_id = upsert_match_result(conn, finding_id, asset_id, "high", "cpe exact match")
    second_id = upsert_match_result(conn, finding_id, asset_id, "medium", "vendor/product match")

    assert first_id == second_id
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM match_results WHERE finding_id = %s AND asset_id = %s", (finding_id, asset_id))
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT confidence, match_reason FROM match_results WHERE id = %s", (first_id,))
        confidence, match_reason = cur.fetchone()
    assert confidence == "medium"
    assert match_reason == "vendor/product match"


def test_insert_alert_job_do_nothing_on_conflict(conn):
    raw_finding_id = _insert_raw_finding(conn)
    finding_id = upsert_normalized_finding(conn, raw_finding_id, _sample_finding())
    asset_id = _insert_asset(conn)
    match_result_id = upsert_match_result(conn, finding_id, asset_id, "high", "cpe exact match")

    first_id = insert_alert_job(conn, match_result_id, "owner@example.com", "Subject A", "Body A")
    second_id = insert_alert_job(conn, match_result_id, "owner@example.com", "Subject B", "Body B")

    assert first_id is not None
    assert second_id is None
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM alert_jobs WHERE match_result_id = %s", (match_result_id,))
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT subject FROM alert_jobs WHERE id = %s", (first_id,))
        assert cur.fetchone()[0] == "Subject A"
