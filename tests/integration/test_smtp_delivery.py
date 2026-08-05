"""End-to-end SMTP delivery test: a fixture NVD finding flows all the way
from the scrape orchestrator through to a real (fake) SMTP server.

Requires a live PostgreSQL instance: `docker compose up -d postgres`.
Uses the shared db_conn/smtp_server fixtures from tests/conftest.py.
"""

import os

import psycopg
import pytest

from src.alerts.smtp_client import SmtpClient
from src.alerts.worker import claim_and_send
from src.config import AppConfig
from src.db.migration_runner import run_migrations
from src.db.seed import seed_assets
from src.scraper.orchestrator import run_scrape_cycle

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


class _FakeNvdClient:
    """Returns one fixture NVD finding that structurally matches the
    seeded nginx asset (same CPE product identity, version range covering
    the seeded version) -- guaranteed high-confidence match."""

    def fetch(self):
        return [
            {
                "source": "nvd",
                "external_id": "CVE-2099-4242",
                "raw_payload": {
                    "id": "CVE-2099-4242",
                    "descriptions": [
                        {"lang": "en", "value": "A fixture buffer overflow vulnerability in nginx."}
                    ],
                    "metrics": {
                        "cvssMetricV31": [
                            {
                                "type": "Primary",
                                "cvssData": {"baseScore": 9.1, "baseSeverity": "CRITICAL"},
                            }
                        ]
                    },
                    "configurations": [
                        {
                            "nodes": [
                                {
                                    "cpeMatch": [
                                        {
                                            "vulnerable": True,
                                            "criteria": "cpe:2.3:a:igor_sysoev:nginx:*:*:*:*:*:*:*:*",
                                            "versionEndExcluding": "1.26.0",
                                        }
                                    ]
                                }
                            ]
                        }
                    ],
                },
                "payload_hash": "",
            }
        ]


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
        cur.execute("DELETE FROM scrape_runs")
        cur.execute("DELETE FROM asset_aliases")
        cur.execute("DELETE FROM assets")
    connection.commit()
    seed_assets(connection)
    yield connection
    connection.close()


def test_smtp_end_to_end(seeded_conn, smtp_server):
    handler, port = smtp_server
    scrape_config = AppConfig(
        database_url=DATABASE_URL,
        smtp_host="localhost",
        smtp_port=port,
        smtp_username="testuser",
        smtp_password="testpass",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=555111,
        alert_max_attempts=5,
    )

    run_scrape_cycle(seeded_conn, {"nvd": _FakeNvdClient()}, scrape_config)

    smtp_client = SmtpClient(scrape_config)
    processed = claim_and_send(seeded_conn, smtp_client, scrape_config)
    assert processed == 1

    assert len(handler.messages) == 1
    delivered = handler.messages[0]["content"]

    assert "nginx" in delivered  # asset name
    assert "1.25.3" in delivered  # asset version (seed_assets)
    # finding title: the NVD normalizer falls back to the CVE ID as title
    # when cisaVulnerabilityName is absent (this fixture has no CISA KEV
    # entry) -- see study-notes section 14.
    assert "CVE-2099-4242" in delivered
    assert "9.1" in delivered  # CVSS score
    assert "high" in delivered  # confidence
    assert "nvd" in delivered  # source
