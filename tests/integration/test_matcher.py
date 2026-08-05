"""Integration tests for match_finding: all three confidence stages against
the real seeded assets.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os
from datetime import datetime, timezone
from decimal import Decimal

import psycopg
import pytest

from src.db.migration_runner import run_migrations
from src.db.seed import seed_assets
from src.matching.matcher import match_finding
from src.normalizer.models import AffectedProduct, NormalizedFinding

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
        cur.execute("DELETE FROM normalized_findings")
        cur.execute("DELETE FROM raw_findings")
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    connection.commit()
    seed_assets(connection)
    yield connection
    connection.close()


def _finding(**overrides) -> NormalizedFinding:
    defaults = dict(
        source="nvd",
        external_id="CVE-2099-0001",
        title="Some finding",
        description="Some description",
        severity="High",
        cvss_score=Decimal("7.5"),
        published_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=None,
        affected_products=[],
    )
    defaults.update(overrides)
    return NormalizedFinding(**defaults)


def _asset_id(conn, name: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM assets WHERE name = %s", (name,))
        return cur.fetchone()[0]


def test_stage1_exact_cpe_match_with_version_in_range(conn):
    finding = _finding(
        affected_products=[
            AffectedProduct(
                vendor="igor_sysoev",
                product="nginx",
                cpe="cpe:2.3:a:igor_sysoev:nginx:*:*:*:*:*:*:*:*",
                purl=None,
                version_range="< 1.26.0",
            )
        ]
    )
    results = match_finding(conn, finding)

    nginx_id = _asset_id(conn, "nginx")
    matched = {r.asset_id: r for r in results}
    assert nginx_id in matched
    assert matched[nginx_id].confidence == "high"


def test_stage1_exact_cpe_match_with_version_out_of_range_does_not_match(conn):
    finding = _finding(
        affected_products=[
            AffectedProduct(
                vendor="igor_sysoev",
                product="nginx",
                cpe="cpe:2.3:a:igor_sysoev:nginx:*:*:*:*:*:*:*:*",
                purl=None,
                version_range=">= 2.0.0",  # nginx seed asset is 1.25.3
            )
        ]
    )
    results = match_finding(conn, finding)
    nginx_id = _asset_id(conn, "nginx")
    assert nginx_id not in {r.asset_id for r in results}


def test_stage2_vendor_product_match_without_cpe(conn):
    finding = _finding(
        affected_products=[
            AffectedProduct(
                vendor="postgresql",
                product="postgresql",
                cpe=None,
                purl=None,
                version_range="<= 16.1",
            )
        ]
    )
    results = match_finding(conn, finding)
    pg_id = _asset_id(conn, "postgresql")
    matched = {r.asset_id: r for r in results}
    assert pg_id in matched
    assert matched[pg_id].confidence == "medium"


def test_stage3_fuzzy_match_on_title_when_no_affected_products(conn):
    # Simulates an Exploit-DB/Full Disclosure finding: no structured
    # affected_products at all, only a title to fuzzy-match against.
    finding = _finding(
        source="exploitdb",
        title="OpenSSL 3.2.0 - heap buffer overflow in certificate parsing",
        affected_products=[],
    )
    results = match_finding(conn, finding)
    openssl_id = _asset_id(conn, "openssl")
    matched = {r.asset_id: r for r in results}
    assert openssl_id in matched
    assert matched[openssl_id].confidence == "low"


def test_unrelated_finding_matches_nothing(conn):
    finding = _finding(
        title="Completely unrelated proprietary enterprise widget vulnerability",
        affected_products=[],
    )
    results = match_finding(conn, finding)
    assert results == []


def test_each_asset_matches_at_most_once_at_highest_confidence(conn):
    # A finding that could plausibly match nginx both structurally (CPE)
    # and by fuzzy title text -- must appear only once, as "high".
    finding = _finding(
        title="nginx vulnerability",
        affected_products=[
            AffectedProduct(
                vendor="igor_sysoev",
                product="nginx",
                cpe="cpe:2.3:a:igor_sysoev:nginx:*:*:*:*:*:*:*:*",
                purl=None,
                version_range="< 1.26.0",
            )
        ],
    )
    results = match_finding(conn, finding)
    nginx_id = _asset_id(conn, "nginx")
    nginx_results = [r for r in results if r.asset_id == nginx_id]
    assert len(nginx_results) == 1
    assert nginx_results[0].confidence == "high"
