"""Property tests for the matcher.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
"""

import os

import psycopg
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.db.migration_runner import run_migrations
from src.db.seed import seed_assets
from src.matching.matcher import match_finding
from src.matching.version_ranges import is_version_in_range
from src.normalizer.models import AffectedProduct, NormalizedFinding

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)

run_migrations(DATABASE_URL)  # once at import time, not per example -- see study-notes

_TEST_ASSET_NAME = "property11-test-asset"

# Postgres text columns reject NUL (0x00) bytes outright -- filter them out
# rather than let Hypothesis surface a DataError unrelated to what this
# property is actually testing (same fix as test_raw_findings.py).
_TEXT_NO_NUL = st.text(min_size=1, max_size=20).filter(lambda s: "\x00" not in s)


def _versions():
    return st.builds(
        lambda a, b, c: f"{a}.{b}.{c}",
        st.integers(min_value=0, max_value=20),
        st.integers(min_value=0, max_value=20),
        st.integers(min_value=0, max_value=20),
    )


# Feature: vulnerability-monitor, Property 11: Structured match requires version-range inclusion
@given(_versions(), _versions(), st.sampled_from(["<", "<=", ">", ">="]))
@settings(max_examples=50, deadline=None)
def test_structured_match_requires_version_in_range(asset_version, bound_version, op):
    version_range = f"{op} {bound_version}"

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM asset_aliases WHERE asset_id IN "
                "(SELECT id FROM assets WHERE name = %s)",
                (_TEST_ASSET_NAME,),
            )
            cur.execute("DELETE FROM assets WHERE name = %s", (_TEST_ASSET_NAME,))
            cur.execute(
                """
                INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
                VALUES (%s, 'testvendor', 'testproduct', %s, 'test@example.com', 'dev', 'low')
                RETURNING id
                """,
                (_TEST_ASSET_NAME, asset_version),
            )
            asset_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO asset_aliases (asset_id, alias_type, alias_value) VALUES (%s, 'cpe', %s)",
                (asset_id, "cpe:2.3:a:testvendor:testproduct:*:*:*:*:*:*:*:*"),
            )
        conn.commit()

        # Title deliberately unrelated to "testvendor"/"testproduct" so
        # Stage 3 (fuzzy) can't produce a match that would confound this
        # property, which is specifically about Stage 1/2's version gate.
        finding = NormalizedFinding(
            source="nvd",
            external_id="CVE-2099-9999",
            title="zzz-unrelated-title-zzz",
            description="zzz",
            severity="High",
            cvss_score=None,
            published_at=None,
            updated_at=None,
            affected_products=[
                AffectedProduct(
                    vendor="testvendor",
                    product="testproduct",
                    cpe="cpe:2.3:a:testvendor:testproduct:*:*:*:*:*:*:*:*",
                    purl=None,
                    version_range=version_range,
                )
            ],
        )

        results = match_finding(conn, finding)
        matched_ids = {r.asset_id for r in results}

    assert (asset_id in matched_ids) == is_version_in_range(asset_version, version_range)


@pytest.fixture
def seeded_conn():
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


def _affected_products():
    vendor_pool = st.sampled_from(
        ["igor_sysoev", "postgresql", "openssl", "apache", "linux", "randomvendor"]
    )
    product_pool = st.sampled_from(
        ["nginx", "postgresql", "openssl", "http_server", "linux_kernel", "randomproduct"]
    )
    return st.builds(
        lambda vendor, product, has_range: AffectedProduct(
            vendor=vendor,
            product=product,
            cpe=None,
            purl=None,
            version_range=">= 0.0.1" if has_range else None,
        ),
        vendor_pool,
        product_pool,
        st.booleans(),
    )


def _random_findings():
    return st.builds(
        lambda title, products: NormalizedFinding(
            source="nvd",
            external_id="CVE-2099-0000",
            title=title,
            description="d",
            severity="Unknown",
            cvss_score=None,
            published_at=None,
            updated_at=None,
            affected_products=products,
        ),
        _TEXT_NO_NUL,
        st.lists(_affected_products(), max_size=6),
    )


# Feature: vulnerability-monitor, Property 12: Match result count bounded by asset count
# suppress_health_check: seeded_conn is a function-scoped fixture that
# Hypothesis reuses across all generated examples rather than resetting
# per example -- safe here because no example mutates the assets table
# itself, only reads it and writes unrelated match_results rows.
@given(_random_findings())
@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
def test_match_count_bounded_by_asset_count(seeded_conn, finding):
    with seeded_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM assets")
        asset_count = cur.fetchone()[0]

    results = match_finding(seeded_conn, finding)
    asset_ids = [r.asset_id for r in results]

    assert len(results) <= asset_count
    assert len(asset_ids) == len(set(asset_ids))
