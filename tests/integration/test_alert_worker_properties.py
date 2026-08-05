"""Property tests for the alert worker.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import itertools
import os
from datetime import datetime, timedelta, timezone

import psycopg
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.alerts.smtp_client import SmtpDeliveryError
from src.alerts.worker import claim_and_send
from src.config import AppConfig
from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

_email_counter = itertools.count()


class _FakeSmtpClient:
    def __init__(self, should_fail: bool = False):
        self.should_fail = should_fail
        self.sent: list[str] = []

    def send_email(self, recipient_email: str, subject: str, body: str) -> None:
        if self.should_fail:
            raise SmtpDeliveryError("simulated failure")
        self.sent.append(recipient_email)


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


run_migrations(DATABASE_URL)  # once at import time, not per example -- see study-notes


def _fresh_connection() -> psycopg.Connection:
    conn = psycopg.connect(DATABASE_URL)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM alert_attempts")
        cur.execute("DELETE FROM alert_jobs")
        cur.execute("DELETE FROM match_results")
        cur.execute("DELETE FROM normalized_findings")
        cur.execute("DELETE FROM raw_findings")
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    conn.commit()
    return conn


def _insert_asset_and_finding(conn) -> int:
    unique = next(_email_counter)
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES (%s, 'v', 'p', '1.0.0', 'owner@example.com', 'prod', 'high')
            RETURNING id
            """,
            (f"worker-prop-asset-{unique}",),
        )
        asset_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO raw_findings (source, external_id, raw_payload, payload_hash)
            VALUES ('nvd', %s, '{}', 'h')
            RETURNING id
            """,
            (f"CVE-2099-{unique}",),
        )
        raw_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO normalized_findings (raw_finding_id, source, external_id, title, description, severity)
            VALUES (%s, 'nvd', %s, 't', 'd', 'High')
            RETURNING id
            """,
            (raw_id, f"CVE-2099-{unique}"),
        )
        finding_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO match_results (finding_id, asset_id, confidence, match_reason) "
            "VALUES (%s, %s, 'high', 'test') RETURNING id",
            (finding_id, asset_id),
        )
        match_result_id = cur.fetchone()[0]
    conn.commit()
    return match_result_id


def _insert_alert_job(conn, match_result_id, attempts=0, status="pending", next_attempt_at=None) -> int:
    next_attempt_at = next_attempt_at or datetime.now(timezone.utc)
    recipient = f"user{next(_email_counter)}@example.com"
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO alert_jobs (match_result_id, status, recipient_email, subject, body, attempts, next_attempt_at)
            VALUES (%s, %s, %s, 'Subject', 'Body', %s, %s)
            RETURNING id
            """,
            (match_result_id, status, recipient, attempts, next_attempt_at),
        )
        job_id = cur.fetchone()[0]
    conn.commit()
    return job_id


# Feature: vulnerability-monitor, Property 8: Worker claims only eligible jobs
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["pending", "sent", "dead"]),
            st.integers(min_value=-120, max_value=120),  # minutes offset from now
        ),
        min_size=1,
        max_size=6,
    )
)
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_worker_claims_only_eligible_jobs(job_specs):
    conn = _fresh_connection()
    try:
        match_result_id = _insert_asset_and_finding(conn)
        job_ids = []
        for status, offset_minutes in job_specs:
            next_attempt_at = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
            job_id = _insert_alert_job(
                conn, match_result_id, status=status, next_attempt_at=next_attempt_at
            )
            eligible = status == "pending" and offset_minutes <= 0
            job_ids.append((job_id, status, eligible))

        smtp = _FakeSmtpClient(should_fail=False)
        claim_and_send(conn, smtp, _config())

        for job_id, original_status, eligible in job_ids:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, claimed_at FROM alert_jobs WHERE id = %s", (job_id,)
                )
                status, claimed_at = cur.fetchone()
            if eligible:
                assert status == "sent"
                assert claimed_at is not None
            else:
                # Untouched: status and claimed_at (still NULL) unchanged.
                assert status == original_status
                assert claimed_at is None
    finally:
        conn.close()


# Feature: vulnerability-monitor, Property 9: Retry-or-dead exhaustion
@given(
    st.integers(min_value=0, max_value=9),  # starting attempts
    st.integers(min_value=1, max_value=10),  # max_attempts
)
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_retry_or_dead_exhaustion(starting_attempts, max_attempts):
    conn = _fresh_connection()
    try:
        match_result_id = _insert_asset_and_finding(conn)
        job_id = _insert_alert_job(conn, match_result_id, attempts=starting_attempts)

        smtp = _FakeSmtpClient(should_fail=True)
        claim_and_send(conn, smtp, _config(max_attempts=max_attempts))

        new_attempts = starting_attempts + 1
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status, attempts, next_attempt_at FROM alert_jobs WHERE id = %s", (job_id,)
            )
            status, attempts, next_attempt_at = cur.fetchone()

        assert attempts == new_attempts
        if new_attempts >= max_attempts:
            assert status == "dead"
        else:
            assert status == "pending"
            expected_minutes = min(5 * (2**new_attempts), 240)
            expected_at = datetime.now(timezone.utc) + timedelta(minutes=expected_minutes)
            assert abs((next_attempt_at - expected_at).total_seconds()) < 60
    finally:
        conn.close()


# Feature: vulnerability-monitor, Property 10: Attempt record precedes status update
@given(st.booleans())
@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_attempt_record_matches_delivery_outcome(should_fail):
    conn = _fresh_connection()
    try:
        match_result_id = _insert_asset_and_finding(conn)
        job_id = _insert_alert_job(conn, match_result_id)

        smtp = _FakeSmtpClient(should_fail=should_fail)
        claim_and_send(conn, smtp, _config())

        with conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM alert_attempts WHERE alert_job_id = %s", (job_id,)
            )
            attempt_rows = cur.fetchall()
            cur.execute("SELECT status FROM alert_jobs WHERE id = %s", (job_id,))
            job_status = cur.fetchone()[0]

        assert len(attempt_rows) == 1
        expected_attempt_status = "failure" if should_fail else "success"
        assert attempt_rows[0][0] == expected_attempt_status
        expected_job_status = "pending" if should_fail else "sent"
        assert job_status == expected_job_status
    finally:
        conn.close()
