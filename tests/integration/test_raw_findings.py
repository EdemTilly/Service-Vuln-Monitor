"""Integration tests for raw finding storage.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
from hypothesis import given, settings
from hypothesis import strategies as st

from src.db.migration_runner import run_migrations
from src.db.repositories import upsert_raw_finding

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

run_migrations(DATABASE_URL)  # once at import time, not per example -- see study-notes

_TEXT_NO_NUL = st.text(min_size=1, max_size=20).filter(lambda s: "\x00" not in s)


def _source_records():
    return st.fixed_dictionaries(
        {
            "source": st.sampled_from(["nvd", "exploitdb", "full_disclosure"]),
            "external_id": _TEXT_NO_NUL,
            "raw_payload": st.dictionaries(_TEXT_NO_NUL, _TEXT_NO_NUL, min_size=1, max_size=5),
            "payload_hash": st.just(""),  # recomputed by upsert_raw_finding; caller value is ignored
        }
    )


# Feature: vulnerability-monitor, Property 2: Raw finding upsert idempotence
@given(_source_records(), st.integers(min_value=1, max_value=5))
@settings(max_examples=25, deadline=None)
def test_raw_finding_upsert_idempotence(record, times):
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM raw_findings WHERE source = %s AND external_id = %s",
                (record["source"], record["external_id"]),
            )
        conn.commit()

        first_id = upsert_raw_finding(conn, record)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT first_seen_at FROM raw_findings WHERE id = %s", (first_id,)
            )
            first_seen_at = cur.fetchone()[0]

        for _ in range(times - 1):
            upsert_raw_finding(conn, record)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, first_seen_at, last_seen_at FROM raw_findings "
                "WHERE source = %s AND external_id = %s",
                (record["source"], record["external_id"]),
            )
            rows = cur.fetchall()

    assert len(rows) == 1
    row_id, final_first_seen_at, last_seen_at = rows[0]
    assert row_id == first_id
    assert final_first_seen_at == first_seen_at
    assert last_seen_at >= first_seen_at
