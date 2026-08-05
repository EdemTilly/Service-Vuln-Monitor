"""Integration tests for the migration runner.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from pathlib import Path

import psycopg

import src.db.migration_runner as migration_runner
from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

_REQUIRED_ENV_VARS = [
    "DATABASE_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SCRAPE_INTERVAL_HOURS",
    "SCRAPER_LOCK_ID",
    "ALERT_MAX_ATTEMPTS",
]

_VALID_ENV = {
    "DATABASE_URL": DATABASE_URL,
    "SMTP_HOST": "smtp.example.com",
    "SMTP_PORT": "587",
    "SMTP_USERNAME": "user",
    "SMTP_PASSWORD": "pass",
    "SMTP_FROM": "alerts@example.com",
    "SCRAPE_INTERVAL_HOURS": "6",
    "SCRAPER_LOCK_ID": "12345",
    "ALERT_MAX_ATTEMPTS": "5",
}

EXPECTED_TABLES = {
    "assets",
    "asset_aliases",
    "scrape_runs",
    "raw_findings",
    "normalized_findings",
    "finding_affected_products",
    "match_results",
    "alert_jobs",
    "alert_attempts",
}


def _table_names(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
        return {row[0] for row in cur.fetchall()}


def test_migrations_create_all_required_tables():
    run_migrations(DATABASE_URL)
    with psycopg.connect(DATABASE_URL) as conn:
        tables = _table_names(conn)
    assert EXPECTED_TABLES.issubset(tables)


# Feature: vulnerability-monitor, Property 16: Migration idempotence
def test_migrations_idempotent():
    """Running the migration runner a second time against an already-migrated
    database must be a no-op: same tables, same schema_migrations rows."""
    run_migrations(DATABASE_URL)

    with psycopg.connect(DATABASE_URL) as conn:
        tables_before = _table_names(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM schema_migrations")
            migration_count_before = cur.fetchone()[0]

    run_migrations(DATABASE_URL)

    with psycopg.connect(DATABASE_URL) as conn:
        tables_after = _table_names(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM schema_migrations")
            migration_count_after = cur.fetchone()[0]

    assert tables_after == tables_before
    assert migration_count_after == migration_count_before


def test_env_example_completeness():
    """.env.example must document every required variable, each with at
    least one comment line (a description) directly above it."""
    lines = Path(".env.example").read_text(encoding="utf-8").splitlines()

    for var in _REQUIRED_ENV_VARS:
        assign_index = next(
            (i for i, line in enumerate(lines) if line.startswith(f"{var}=")), None
        )
        assert assign_index is not None, f"{var} not found in .env.example"
        assert assign_index > 0 and lines[assign_index - 1].lstrip().startswith("#"), (
            f"{var} has no description comment above it"
        )


def test_startup_rejects_missing_vars(monkeypatch):
    for var in _REQUIRED_ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    # DATABASE_URL specifically absent -- everything else also unset, but
    # the point is that startup must not silently proceed without it.
    exit_code = migration_runner.main()
    assert exit_code != 0


def test_migration_runner_exits_zero(monkeypatch):
    run_migrations(DATABASE_URL)  # ensure the DB is already fully migrated
    for key, value in _VALID_ENV.items():
        monkeypatch.setenv(key, value)

    exit_code = migration_runner.main()
    assert exit_code == 0
