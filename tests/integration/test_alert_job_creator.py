"""Integration tests for create_alert_jobs_for_match.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
import pytest

from src.alerts.job_creator import Asset, create_alert_jobs_for_match
from src.db.migration_runner import run_migrations
from src.db.repositories import upsert_match_result, upsert_normalized_finding, upsert_raw_finding
from src.matching.matcher import MatchResult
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


def _finding(**overrides) -> NormalizedFinding:
    defaults = dict(
        source="nvd",
        external_id="CVE-2099-0001",
        title="Sample finding",
        description="Sample description",
        severity="High",
        cvss_score=Decimal("7.5"),
        published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=None,
        affected_products=[],
    )
    defaults.update(overrides)
    return NormalizedFinding(**defaults)


def _make_match_result(conn, confidence: str, owner_email: str) -> tuple[MatchResult, Asset]:
    # owner_email is NOT NULL on assets (a deliberate Task 1 schema choice --
    # see study-notes section 1), so the only storable "missing" values are
    # empty/whitespace strings, never a true SQL NULL.
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES ('test-asset', 'testvendor', 'testproduct', '1.0.0', %s, 'prod', 'high')
            RETURNING id
            """,
            (owner_email,),
        )
        asset_id = cur.fetchone()[0]
    conn.commit()

    finding = _finding()
    raw_id = upsert_raw_finding(
        conn, {"source": "nvd", "external_id": finding.external_id, "raw_payload": {}, "payload_hash": ""}
    )
    finding_id = upsert_normalized_finding(conn, raw_id, finding)
    match_result_id = upsert_match_result(conn, finding_id, asset_id, confidence, "test match reason")

    asset = Asset(id=asset_id, name="test-asset", version="1.0.0", owner_email=owner_email)
    match = MatchResult(
        asset_id=asset_id,
        confidence=confidence,
        match_reason="test match reason",
        match_result_id=match_result_id,
    )
    return match, asset


def test_high_confidence_with_email_creates_job(conn):
    match, asset = _make_match_result(conn, "high", "owner@example.com")
    finding = _finding()

    job_id = create_alert_jobs_for_match(conn, match, asset, finding)

    assert job_id is not None
    with conn.cursor() as cur:
        cur.execute("SELECT status, attempts, recipient_email FROM alert_jobs WHERE id = %s", (job_id,))
        status, attempts, recipient = cur.fetchone()
    assert status == "pending"
    assert attempts == 0
    assert recipient == "owner@example.com"


def test_medium_confidence_with_email_creates_job(conn):
    match, asset = _make_match_result(conn, "medium", "owner@example.com")
    finding = _finding()

    job_id = create_alert_jobs_for_match(conn, match, asset, finding)
    assert job_id is not None


def test_low_confidence_skips_silently(conn):
    match, asset = _make_match_result(conn, "low", "owner@example.com")
    finding = _finding()

    assert create_alert_jobs_for_match(conn, match, asset, finding) is None
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM alert_jobs")
        assert cur.fetchone()[0] == 0


def test_empty_owner_email_skips_silently(conn):
    match, asset = _make_match_result(conn, "high", "")
    finding = _finding()

    assert create_alert_jobs_for_match(conn, match, asset, finding) is None


def test_whitespace_only_owner_email_skips_silently(conn):
    match, asset = _make_match_result(conn, "high", "   ")
    finding = _finding()

    assert create_alert_jobs_for_match(conn, match, asset, finding) is None


def test_duplicate_call_does_not_create_second_job(conn):
    match, asset = _make_match_result(conn, "high", "owner@example.com")
    finding = _finding()

    first_id = create_alert_jobs_for_match(conn, match, asset, finding)
    second_id = create_alert_jobs_for_match(conn, match, asset, finding)

    assert first_id is not None
    assert second_id is None
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM alert_jobs")
        assert cur.fetchone()[0] == 1
