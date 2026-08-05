"""Thorough schema verification: every table's columns, foreign keys,
unique constraints, and indexes, after running migrations on an empty DB.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

from src.db.migration_runner import run_migrations

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

_EXPECTED_COLUMNS = {
    "assets": {
        "id", "name", "vendor", "product", "version", "owner_email",
        "environment", "criticality", "created_at", "updated_at",
    },
    "asset_aliases": {"id", "asset_id", "alias_type", "alias_value"},
    "scrape_runs": {"id", "source", "status", "started_at", "finished_at", "error_message"},
    "raw_findings": {
        "id", "source", "external_id", "raw_payload", "payload_hash",
        "first_seen_at", "last_seen_at",
    },
    "normalized_findings": {
        "id", "raw_finding_id", "source", "external_id", "title", "description",
        "severity", "cvss_score", "published_at", "updated_at",
    },
    "finding_affected_products": {
        "id", "finding_id", "vendor", "product", "cpe", "purl", "version_range",
    },
    "match_results": {
        "id", "finding_id", "asset_id", "confidence", "match_reason", "created_at",
    },
    "alert_jobs": {
        "id", "match_result_id", "status", "recipient_email", "subject", "body",
        "attempts", "next_attempt_at", "claimed_at", "sent_at", "last_error",
    },
    "alert_attempts": {
        "id", "alert_job_id", "attempted_at", "status", "smtp_response", "error_message",
    },
}

_EXPECTED_FOREIGN_KEYS = {
    ("asset_aliases", "asset_id", "assets"),
    ("normalized_findings", "raw_finding_id", "raw_findings"),
    ("finding_affected_products", "finding_id", "normalized_findings"),
    ("match_results", "finding_id", "normalized_findings"),
    ("match_results", "asset_id", "assets"),
    ("alert_jobs", "match_result_id", "match_results"),
    ("alert_attempts", "alert_job_id", "alert_jobs"),
}

_EXPECTED_UNIQUE_CONSTRAINTS = {
    # (table, frozenset(columns))
    ("raw_findings", frozenset({"source", "external_id"})),
    ("normalized_findings", frozenset({"source", "external_id"})),
    ("asset_aliases", frozenset({"asset_id", "alias_type", "alias_value"})),
    ("match_results", frozenset({"finding_id", "asset_id"})),
    ("alert_jobs", frozenset({"match_result_id", "recipient_email"})),
}

_EXPECTED_INDEXES = {
    "idx_asset_aliases_type_value",
    "idx_asset_aliases_asset_id",
    "idx_assets_name_trgm",
    "idx_assets_product_trgm",
    "idx_raw_findings_source_extid",
    "idx_normalized_findings_source_extid",
    "idx_normalized_findings_desc_fts",
    "idx_alert_jobs_pending",
}


def _columns(conn, table: str) -> set[str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s",
            (table,),
        )
        return {row[0] for row in cur.fetchall()}


def _foreign_keys(conn) -> set[tuple[str, str, str]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT tc.table_name, kcu.column_name, ccu.table_name AS foreign_table
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON tc.constraint_name = ccu.constraint_name AND tc.table_schema = ccu.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = 'public'
            """
        )
        return {(row[0], row[1], row[2]) for row in cur.fetchall()}


def _unique_constraints(conn) -> set[tuple[str, frozenset]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT tc.table_name, tc.constraint_name, kcu.column_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            WHERE tc.constraint_type = 'UNIQUE' AND tc.table_schema = 'public'
            """
        )
        rows = cur.fetchall()
        # Also include unique indexes not registered as table constraints
        # (CREATE UNIQUE INDEX doesn't create a named UNIQUE constraint row).
        cur.execute(
            """
            SELECT t.relname AS table_name, i.relname AS index_name, a.attname AS column_name
            FROM pg_index ix
            JOIN pg_class t ON t.oid = ix.indrelid
            JOIN pg_class i ON i.oid = ix.indexrelid
            JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(ix.indkey)
            WHERE ix.indisunique AND t.relnamespace = 'public'::regnamespace
            """
        )
        rows += cur.fetchall()

    grouped: dict[tuple[str, str], set[str]] = {}
    for table_name, constraint_name, column_name in rows:
        grouped.setdefault((table_name, constraint_name), set()).add(column_name)

    return {(table, frozenset(columns)) for (table, _name), columns in grouped.items()}


def _index_names(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT indexname FROM pg_indexes WHERE schemaname = 'public'")
        return {row[0] for row in cur.fetchall()}


def test_all_tables_have_expected_columns(db_conn):
    for table, expected in _EXPECTED_COLUMNS.items():
        actual = _columns(db_conn, table)
        assert expected <= actual, f"{table} missing columns: {expected - actual}"


def test_all_expected_foreign_keys_exist(db_conn):
    actual = _foreign_keys(db_conn)
    assert _EXPECTED_FOREIGN_KEYS <= actual, f"missing FKs: {_EXPECTED_FOREIGN_KEYS - actual}"


def test_all_expected_unique_constraints_exist(db_conn):
    actual = _unique_constraints(db_conn)
    missing = _EXPECTED_UNIQUE_CONSTRAINTS - actual
    assert not missing, f"missing unique constraints: {missing}"


def test_all_expected_indexes_exist(db_conn):
    actual = _index_names(db_conn)
    missing = _EXPECTED_INDEXES - actual
    assert not missing, f"missing indexes: {missing}"


def test_migrations_idempotent_on_full_schema(db_conn):
    run_migrations(DATABASE_URL)  # already migrated by the db_conn fixture; run again
    with db_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM schema_migrations")
        count_after = cur.fetchone()[0]
    assert count_after == 8  # 0001-0008
