"""Full pipeline concurrency tests: real concurrent workers and scrapers,
using actual threads racing against the same database -- not a simulated
single-connection-holds-the-lock trick.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
import threading
import time

import psycopg
import pytest

from src.alerts.smtp_client import SmtpDeliveryError
from src.alerts.worker import claim_and_send
from src.config import AppConfig
from src.db.migration_runner import run_migrations
from src.scraper.orchestrator import run_scrape_cycle

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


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
    yield connection
    connection.close()


def _insert_asset_and_finding(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
            VALUES ('pipeline-test-asset', 'v', 'p', '1.0.0', 'owner@example.com', 'prod', 'high')
            RETURNING id
            """
        )
        asset_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO raw_findings (source, external_id, raw_payload, payload_hash) "
            "VALUES ('nvd', 'CVE-2099-9000', '{}', 'h') RETURNING id"
        )
        raw_id = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO normalized_findings (raw_finding_id, source, external_id, title, description, severity) "
            "VALUES (%s, 'nvd', 'CVE-2099-9000', 't', 'd', 'High') RETURNING id",
            (raw_id,),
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


class _FakeSmtpClient:
    """Thread-safe-enough fake: no shared mutable state beyond appending to
    a list, which the GIL makes safe for this simple case."""

    def __init__(self, sent_log: list, should_fail: bool = False):
        self.sent_log = sent_log
        self.should_fail = should_fail

    def send_email(self, recipient_email, subject, body):
        if self.should_fail:
            raise SmtpDeliveryError("simulated failure")
        self.sent_log.append(recipient_email)


def test_concurrent_workers_never_claim_the_same_job(conn):
    match_result_id = _insert_asset_and_finding(conn)
    job_count = 10
    with conn.cursor() as cur:
        for i in range(job_count):
            cur.execute(
                """
                INSERT INTO alert_jobs (match_result_id, status, recipient_email, subject, body)
                VALUES (%s, 'pending', %s, 'Subject', 'Body')
                """,
                (match_result_id, f"worker{i}@example.com"),
            )
    conn.commit()

    results = {}

    def _worker_thread(name: str):
        own_conn = psycopg.connect(DATABASE_URL)
        sent_log: list = []
        try:
            processed = claim_and_send(own_conn, _FakeSmtpClient(sent_log), _config(1))
            results[name] = processed
        finally:
            own_conn.close()

    threads = [threading.Thread(target=_worker_thread, args=(f"t{i}",)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert sum(results.values()) == job_count

    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM alert_jobs WHERE match_result_id = %s AND status = 'sent'",
            (match_result_id,),
        )
        assert cur.fetchone()[0] == job_count
        # Exactly one attempt per job -- never claimed and processed twice.
        cur.execute(
            "SELECT alert_job_id, count(*) FROM alert_attempts GROUP BY alert_job_id HAVING count(*) != 1"
        )
        assert cur.fetchall() == []


class _SlowFakeSourceClient:
    """Signals lock_acquired (if given) the instant fetch() is entered --
    since run_scrape_cycle acquires the advisory lock before ever calling
    fetch(), that signal means "the lock is now held" -- then sleeps to
    hold it open long enough for a second scraper to genuinely race
    against it. Deterministic ordering via the event, not a guessed sleep
    duration on the other side (a fixed sleep() before starting the second
    thread proved flaky: thread-start scheduling delay isn't bounded)."""

    def __init__(self, delay_seconds: float, lock_acquired: threading.Event | None = None):
        self._delay_seconds = delay_seconds
        self._lock_acquired = lock_acquired

    def fetch(self):
        if self._lock_acquired is not None:
            self._lock_acquired.set()
        time.sleep(self._delay_seconds)
        return []


def test_concurrent_scrapers_second_one_skips(conn):
    lock_id = 987654321
    lock_acquired = threading.Event()

    def _slow_scraper():
        own_conn = psycopg.connect(DATABASE_URL)
        try:
            client = _SlowFakeSourceClient(1.0, lock_acquired=lock_acquired)
            run_scrape_cycle(own_conn, {"nvd": client}, _config(lock_id))
        finally:
            own_conn.close()

    def _fast_scraper():
        assert lock_acquired.wait(timeout=10), "slow scraper never signalled lock acquisition"
        own_conn = psycopg.connect(DATABASE_URL)
        try:
            client = _SlowFakeSourceClient(0.0)
            run_scrape_cycle(own_conn, {"nvd": client}, _config(lock_id))
        finally:
            own_conn.close()

    slow = threading.Thread(target=_slow_scraper)
    fast = threading.Thread(target=_fast_scraper)
    slow.start()
    fast.start()
    slow.join(timeout=30)
    fast.join(timeout=30)

    # Both threads write to the same scrape_runs table for the same
    # source -- there's no reliable way to attribute a specific row back
    # to a specific thread by timestamp (the "fast" cycle's own started_at
    # capture happens later in wall-clock time than "slow"'s, but "fast"
    # finishes near-instantly since it never sleeps, so ordering by
    # started_at doesn't track "which thread wrote this row"). Check the
    # set of outcomes instead: exactly one succeeded, exactly one skipped.
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, error_message FROM scrape_runs WHERE source = 'nvd' ORDER BY id"
        )
        rows = cur.fetchall()

    assert len(rows) == 2
    statuses = [status for status, _ in rows]
    assert statuses.count("succeeded") == 1
    assert statuses.count("skipped") == 1
    skipped_row = next(row for row in rows if row[0] == "skipped")
    assert skipped_row[1] == "lock_contention"
