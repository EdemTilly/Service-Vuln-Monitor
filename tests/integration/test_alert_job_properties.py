"""Property tests for create_alert_jobs_for_match.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
from hypothesis import given, settings
from hypothesis import strategies as st

from src.alerts.job_creator import Asset, create_alert_jobs_for_match
from src.db.migration_runner import run_migrations
from src.db.repositories import upsert_match_result, upsert_normalized_finding, upsert_raw_finding
from src.matching.matcher import MatchResult
from src.normalizer.models import NormalizedFinding

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

run_migrations(DATABASE_URL)  # once at import time, not per example -- see study-notes

_TEXT_NO_NUL = st.text(min_size=1, max_size=20).filter(lambda s: "\x00" not in s)


def _confidences():
    return st.sampled_from(["high", "medium", "low"])


def _owner_emails():
    # A mix of valid-looking emails and the empty/whitespace values that
    # represent "missing" (NULL isn't reachable -- see study-notes 22).
    return st.one_of(
        st.just(""),
        st.just("   "),
        st.builds(lambda n: f"owner{n}@example.com", st.integers(min_value=1, max_value=999999)),
    )


def _findings():
    return st.builds(
        lambda title, cvss, source: NormalizedFinding(
            source=source,
            external_id="CVE-2099-0001",
            title=title,
            description="d",
            severity="High",
            cvss_score=cvss,
            published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            updated_at=None,
            affected_products=[],
        ),
        _TEXT_NO_NUL,
        st.one_of(st.none(), st.builds(lambda n: Decimal(n) / 10, st.integers(min_value=0, max_value=100))),
        st.sampled_from(["nvd", "exploitdb", "full_disclosure"]),
    )


def _setup(conn, confidence, owner_email, finding) -> tuple[MatchResult, Asset]:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES ('prop-test-asset', 'propvendor', 'propproduct', '1.0.0', %s, 'prod', 'high')
            RETURNING id
            """,
            (owner_email,),
        )
        asset_id = cur.fetchone()[0]
    conn.commit()

    raw_id = upsert_raw_finding(
        conn, {"source": finding.source, "external_id": finding.external_id, "raw_payload": {}, "payload_hash": ""}
    )
    finding_id = upsert_normalized_finding(conn, raw_id, finding)
    match_result_id = upsert_match_result(conn, finding_id, asset_id, confidence, "prop match reason")

    asset = Asset(id=asset_id, name="prop-test-asset", version="1.0.0", owner_email=owner_email)
    match = MatchResult(
        asset_id=asset_id,
        confidence=confidence,
        match_reason="prop match reason",
        match_result_id=match_result_id,
    )
    return match, asset


# Feature: vulnerability-monitor, Property 6: Confidence gates alert job creation
@given(_confidences(), _owner_emails(), _findings())
@settings(max_examples=100, deadline=None)
def test_confidence_gates_alert_job_creation(confidence, owner_email, finding):
    with psycopg.connect(DATABASE_URL) as conn:
        match, asset = _setup(conn, confidence, owner_email, finding)

        job_id = create_alert_jobs_for_match(conn, match, asset, finding)

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM alert_jobs WHERE match_result_id = %s", (match.match_result_id,))
            count = cur.fetchone()[0]

    expected_created = confidence in ("high", "medium") and owner_email.strip() != ""
    assert count == (1 if expected_created else 0)
    assert (job_id is not None) == expected_created


# Feature: vulnerability-monitor, Property 7: Alert job content completeness
@given(st.sampled_from(["high", "medium"]), _findings())
@settings(max_examples=100, deadline=None)
def test_alert_job_content_completeness(confidence, finding):
    with psycopg.connect(DATABASE_URL) as conn:
        match, asset = _setup(conn, confidence, "owner@example.com", finding)

        job_id = create_alert_jobs_for_match(conn, match, asset, finding)
        assert job_id is not None

        with conn.cursor() as cur:
            cur.execute("SELECT subject, body FROM alert_jobs WHERE id = %s", (job_id,))
            subject, body = cur.fetchone()

    combined = subject + " " + body
    assert asset.name in combined
    assert asset.version in combined
    assert finding.title in combined
    assert confidence in combined
    assert finding.source in combined
    assert match.match_reason in combined

    expected_cvss = str(finding.cvss_score) if finding.cvss_score is not None else "N/A"
    assert expected_cvss in combined
