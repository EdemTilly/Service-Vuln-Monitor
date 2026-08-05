"""Integration property test: normalized finding upsert idempotence.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
from hypothesis import given, settings
from hypothesis import strategies as st

from src.db.migration_runner import run_migrations
from src.db.repositories import upsert_normalized_finding, upsert_raw_finding
from src.normalizer import normalize
from tests.strategies import raw_findings_from_any_source

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


# Feature: vulnerability-monitor, Property 5: Normalised finding upsert idempotence
@given(raw_findings_from_any_source(), st.integers(min_value=1, max_value=5))
@settings(max_examples=25, deadline=None)
def test_normalized_finding_upsert_idempotence(record, times):
    run_migrations(DATABASE_URL)
    finding = normalize(record)

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM normalized_findings WHERE source = %s AND external_id = %s",
                (finding.source, finding.external_id),
            )
        conn.commit()

        raw_finding_id = upsert_raw_finding(conn, record)
        for _ in range(times):
            upsert_normalized_finding(conn, raw_finding_id, finding)

        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM normalized_findings WHERE source = %s AND external_id = %s",
                (finding.source, finding.external_id),
            )
            count = cur.fetchone()[0]

    assert count == 1
