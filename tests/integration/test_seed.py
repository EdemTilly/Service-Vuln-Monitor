"""Integration tests for asset seed upsert semantics.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
import pytest

from src.db.migration_runner import run_migrations
from src.db.seed import _SEED_ASSETS, seed_assets

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


@pytest.fixture
def conn():
    run_migrations(DATABASE_URL)
    connection = psycopg.connect(DATABASE_URL)
    with connection.cursor() as cur:
        cur.execute("DELETE FROM alert_attempts")
        cur.execute("DELETE FROM alert_jobs")
        cur.execute("DELETE FROM match_results")
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    connection.commit()
    yield connection
    connection.close()


def test_seed_assets_inserts_at_least_five_assets(conn):
    seed_assets(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM assets")
        assert cur.fetchone()[0] >= 5


def test_seed_assets_inserts_aliases_for_every_asset(conn):
    seed_assets(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM asset_aliases WHERE alias_type = 'cpe'")
        cpe_count = cur.fetchone()[0]
    assert cpe_count == len(_SEED_ASSETS)


def test_seed_assets_is_idempotent_no_duplicates(conn):
    seed_assets(conn)
    seed_assets(conn)

    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM assets")
        asset_count = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM asset_aliases")
        alias_count = cur.fetchone()[0]

    assert asset_count == len(_SEED_ASSETS)
    assert alias_count == sum(len(a["aliases"]) for a in _SEED_ASSETS)
