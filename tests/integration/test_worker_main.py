"""Integration tests for the alert worker entry point.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg

import src.worker.main as worker_main
from src.alerts.smtp_client import SmtpDeliveryError
from src.config import AppConfig
from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

_REQUIRED_ENV_VARS = [
    "DATABASE_URL", "SMTP_HOST", "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD",
    "SMTP_FROM", "SCRAPE_INTERVAL_HOURS", "SCRAPER_LOCK_ID", "ALERT_MAX_ATTEMPTS",
]


class _FakeSmtpClient:
    def __init__(self):
        self.sent = []

    def send_email(self, recipient_email, subject, body):
        self.sent.append(recipient_email)


def _config() -> AppConfig:
    return AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=1,
        smtp_username="u",
        smtp_password="p",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=1,
        alert_max_attempts=5,
    )


def test_main_returns_nonzero_when_config_invalid(monkeypatch):
    for var in _REQUIRED_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    assert worker_main.main() != 0


def test_run_forever_stops_at_bounded_iterations_when_idle(monkeypatch):
    run_migrations(DATABASE_URL)
    monkeypatch.setattr(worker_main.time, "sleep", lambda seconds: None)

    conn = psycopg.connect(DATABASE_URL)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM alert_attempts")
        cur.execute("DELETE FROM alert_jobs")
    conn.commit()

    try:
        # No pending jobs exist -- each iteration processes 0. This just
        # confirms the loop respects `iterations` and returns rather than
        # spinning forever, with no real work to do.
        worker_main.run_forever(conn, _FakeSmtpClient(), _config(), iterations=3)
    finally:
        conn.close()
