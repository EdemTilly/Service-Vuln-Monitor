"""Integration tests for the migration runner.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg

from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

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
