"""Integration tests for the alert worker: claim_and_send().

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from src.alerts.smtp_client import SmtpDeliveryError
from src.alerts.worker import claim_and_send
from src.config import AppConfig
from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


class _FakeSmtpClient:
    """Test double for SmtpClient: duck-types send_email(), controllable
    to always succeed or always raise."""

    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.sent: list[tuple[str, str, str]] = []

    def send_email(self, recipient_email: str, subject: str, body: str) -> None:
        if self.should_fail:
            raise SmtpDeliveryError("simulated failure")
        self.sent.append((recipient_email, subject, body))


def _config(max_attempts: int = 5) -> AppConfig:
    return AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=1,
        smtp_username="u",
        smtp_password="p",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=1,
        alert_max_attempts=max_attempts,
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


def _insert_asset_and_finding(conn) -> int:
    """Sets up one asset + normalized finding + match result, returns the
    match_result_id (the FK alert_jobs rows need)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES ('worker-test-asset', 'v', 'p', '1.0.0', 'owner@example.com', 'prod', 'high')
            RETURNING id
            """
        )
        asset_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO raw_findings (source, external_id, raw_payload, payload_hash)
            VALUES ('nvd', 'CVE-2099-1111', '{}', 'h')
            RETURNING id
            """
        )
        raw_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO normalized_findings (raw_finding_id, source, external_id, title, description, severity)
            VALUES (%s, 'nvd', 'CVE-2099-1111', 't', 'd', 'High')
            RETURNING id
            """,
            (raw_id,),
        )
        finding_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO match_results (finding_id, asset_id, confidence, match_reason)
            VALUES (%s, %s, 'high', 'test')
            RETURNING id
            """,
            (finding_id, asset_id),
        )
        match_result_id = cur.fetchone()[0]
    conn.commit()
    return match_result_id


def _insert_alert_job(
    conn,
    match_result_id: int,
    attempts: int = 0,
    status: str = "pending",
    next_attempt_at: datetime | None = None,
    recipient: str = "owner@example.com",
) -> int:
    next_attempt_at = next_attempt_at or datetime.now(timezone.utc)
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO alert_jobs (match_result_id, status, recipient_email, subject, body, attempts, next_attempt_at)
            VALUES (%s, %s, %s, 'Test Subject', 'Test Body', %s, %s)
            RETURNING id
            """,
            (match_result_id, status, recipient, attempts, next_attempt_at),
        )
        job_id = cur.fetchone()[0]
    conn.commit()
    return job_id


def test_claim_and_send_success_marks_sent_and_records_attempt(conn):
    match_result_id = _insert_asset_and_finding(conn)
    job_id = _insert_alert_job(conn, match_result_id)

    smtp = _FakeSmtpClient(should_fail=False)
    processed = claim_and_send(conn, smtp, _config())

    assert processed == 1
    assert len(smtp.sent) == 1
    with conn.cursor() as cur:
        cur.execute("SELECT status, sent_at, claimed_at FROM alert_jobs WHERE id = %s", (job_id,))
        status, sent_at, claimed_at = cur.fetchone()
        assert status == "sent"
        assert sent_at is not None
        assert claimed_at is not None
        cur.execute("SELECT status FROM alert_attempts WHERE alert_job_id = %s", (job_id,))
        assert cur.fetchone()[0] == "success"


def test_claim_and_send_failure_retries_with_backoff(conn):
    match_result_id = _insert_asset_and_finding(conn)
    job_id = _insert_alert_job(conn, match_result_id, attempts=0)

    smtp = _FakeSmtpClient(should_fail=True)
    processed = claim_and_send(conn, smtp, _config(max_attempts=5))

    assert processed == 1
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, attempts, last_error, next_attempt_at FROM alert_jobs WHERE id = %s",
            (job_id,),
        )
        status, attempts, last_error, next_attempt_at = cur.fetchone()
        cur.execute("SELECT status FROM alert_attempts WHERE alert_job_id = %s", (job_id,))
        assert cur.fetchone()[0] == "failure"

    assert status == "pending"
    assert attempts == 1
    assert last_error is not None
    # attempts=1 -> 5 * 2^1 = 10 minutes
    assert next_attempt_at > datetime.now(timezone.utc) + timedelta(minutes=9)


def test_claim_and_send_marks_dead_at_max_attempts(conn):
    match_result_id = _insert_asset_and_finding(conn)
    # One more failure will bring attempts to 3, equal to max_attempts.
    job_id = _insert_alert_job(conn, match_result_id, attempts=2)

    smtp = _FakeSmtpClient(should_fail=True)
    claim_and_send(conn, smtp, _config(max_attempts=3))

    with conn.cursor() as cur:
        cur.execute("SELECT status, attempts FROM alert_jobs WHERE id = %s", (job_id,))
        status, attempts = cur.fetchone()
    assert status == "dead"
    assert attempts == 3


def test_claim_and_send_skips_not_yet_due_jobs(conn):
    match_result_id = _insert_asset_and_finding(conn)
    _insert_alert_job(
        conn,
        match_result_id,
        recipient="future@example.com",
        next_attempt_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )

    smtp = _FakeSmtpClient()
    processed = claim_and_send(conn, smtp, _config())

    assert processed == 0
    assert smtp.sent == []


def test_claim_and_send_skips_non_pending_jobs(conn):
    match_result_id = _insert_asset_and_finding(conn)
    _insert_alert_job(conn, match_result_id, recipient="sent@example.com", status="sent")
    _insert_alert_job(conn, match_result_id, recipient="dead@example.com", status="dead")

    smtp = _FakeSmtpClient()
    processed = claim_and_send(conn, smtp, _config())

    assert processed == 0


def test_claim_and_send_processes_multiple_due_jobs(conn):
    match_result_id = _insert_asset_and_finding(conn)
    _insert_alert_job(conn, match_result_id, recipient="a@example.com")
    _insert_alert_job(conn, match_result_id, recipient="b@example.com")

    smtp = _FakeSmtpClient()
    processed = claim_and_send(conn, smtp, _config())

    assert processed == 2
    assert len(smtp.sent) == 2
