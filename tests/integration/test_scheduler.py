"""Integration tests for the scraper entry point.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg

import src.scraper.scheduler as scheduler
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


class _CountingSourceClient:
    def __init__(self):
        self.fetch_count = 0

    def fetch(self):
        self.fetch_count += 1
        return []


def _config() -> AppConfig:
    return AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=1,
        smtp_username="u",
        smtp_password="p",
        smtp_from="alerts@example.com",
        scrape_interval_hours=1,
        scraper_lock_id=777001,
        alert_max_attempts=5,
    )


def test_main_returns_nonzero_when_config_invalid(monkeypatch):
    for var in _REQUIRED_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    assert scheduler.main() != 0


def test_run_forever_runs_bounded_iterations(monkeypatch):
    run_migrations(DATABASE_URL)
    # Stub the interval sleep so the test doesn't actually wait an hour
    # between iterations -- iterations is the bound under test, not timing.
    monkeypatch.setattr(scheduler.time, "sleep", lambda seconds: None)

    conn = psycopg.connect(DATABASE_URL)
    try:
        client = _CountingSourceClient()
        scheduler.run_forever(conn, {"nvd": client}, _config(), iterations=3)
        assert client.fetch_count == 3
    finally:
        conn.close()


def test_main_with_once_flag_runs_single_cycle_and_returns(monkeypatch):
    """The Kubernetes CronJob invokes this as `python -m src.scraper.scheduler
    --once`, expecting one scrape cycle and a clean exit -- not the
    infinite loop main() runs without the flag."""
    run_migrations(DATABASE_URL)
    monkeypatch.setattr(scheduler.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(scheduler.sys, "argv", ["scheduler.py", "--once"])

    for key, value in {
        "DATABASE_URL": DATABASE_URL,
        "SMTP_HOST": "localhost",
        "SMTP_PORT": "1",
        "SMTP_USERNAME": "u",
        "SMTP_PASSWORD": "p",
        "SMTP_FROM": "alerts@example.com",
        "SCRAPE_INTERVAL_HOURS": "1",
        "SCRAPER_LOCK_ID": "777002",
        "ALERT_MAX_ATTEMPTS": "5",
    }.items():
        monkeypatch.setenv(key, value)

    client = _CountingSourceClient()
    monkeypatch.setattr(scheduler, "_build_source_clients", lambda: {"nvd": client})

    exit_code = scheduler.main()

    assert exit_code == 0
    assert client.fetch_count == 1


def test_main_without_once_flag_would_loop(monkeypatch):
    """Without --once, main() must still pass iterations=None through to
    run_forever() -- i.e. the CronJob behavior is opt-in, not the default,
    since the same entry point also needs to support running as one
    long-lived process outside Kubernetes."""
    captured = {}

    def _fake_run_forever(conn, source_clients, config, iterations=None):
        captured["iterations"] = iterations

    monkeypatch.setattr(scheduler, "run_forever", _fake_run_forever)
    monkeypatch.setattr(scheduler.sys, "argv", ["scheduler.py"])
    monkeypatch.setattr(scheduler, "run_migrations", lambda database_url: None)

    for key, value in {
        "DATABASE_URL": DATABASE_URL,
        "SMTP_HOST": "localhost",
        "SMTP_PORT": "1",
        "SMTP_USERNAME": "u",
        "SMTP_PASSWORD": "p",
        "SMTP_FROM": "alerts@example.com",
        "SCRAPE_INTERVAL_HOURS": "1",
        "SCRAPER_LOCK_ID": "777003",
        "ALERT_MAX_ATTEMPTS": "5",
    }.items():
        monkeypatch.setenv(key, value)

    exit_code = scheduler.main()

    assert exit_code == 0
    assert captured["iterations"] is None
