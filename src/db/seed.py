"""Asset inventory seed data: representative assets for local development
and matcher testing."""

from __future__ import annotations

import psycopg

# CPEs verified against NVD's live CPE dictionary (services.nvd.nist.gov/rest/json/cpes/2.0)
# rather than guessed -- notably nginx's registered CPE vendor is
# "igor_sysoev" (the original author), not "nginx".
_SEED_ASSETS = [
    {
        "name": "nginx",
        "vendor": "igor_sysoev",
        "product": "nginx",
        "version": "1.25.3",
        "owner_email": "webteam@example.com",
        "environment": "prod",
        "criticality": "high",
        "aliases": [
            ("cpe", "cpe:2.3:a:igor_sysoev:nginx:1.25.3:*:*:*:*:*:*:*"),
            ("purl", "pkg:generic/nginx@1.25.3"),
        ],
    },
    {
        "name": "postgresql",
        "vendor": "postgresql",
        "product": "postgresql",
        "version": "16.1",
        "owner_email": "dbteam@example.com",
        "environment": "prod",
        "criticality": "critical",
        "aliases": [
            ("cpe", "cpe:2.3:a:postgresql:postgresql:16.1:*:*:*:*:*:*:*"),
            ("purl", "pkg:generic/postgresql@16.1"),
        ],
    },
    {
        "name": "openssl",
        "vendor": "openssl",
        "product": "openssl",
        "version": "3.2.0",
        "owner_email": "secteam@example.com",
        "environment": "prod",
        "criticality": "critical",
        "aliases": [
            ("cpe", "cpe:2.3:a:openssl:openssl:3.2.0:*:*:*:*:*:*:*"),
            ("purl", "pkg:generic/openssl@3.2.0"),
        ],
    },
    {
        "name": "apache-httpd",
        "vendor": "apache",
        "product": "http_server",
        "version": "2.4.58",
        "owner_email": "webteam@example.com",
        "environment": "prod",
        "criticality": "high",
        "aliases": [
            ("cpe", "cpe:2.3:a:apache:http_server:2.4.58:*:*:*:*:*:*:*"),
            ("purl", "pkg:generic/httpd@2.4.58"),
        ],
    },
    {
        "name": "linux-kernel",
        "vendor": "linux",
        "product": "linux_kernel",
        "version": "6.6.10",
        "owner_email": "sysadmin@example.com",
        "environment": "prod",
        "criticality": "critical",
        "aliases": [
            ("cpe", "cpe:2.3:o:linux:linux_kernel:6.6.10:*:*:*:*:*:*:*"),
        ],
    },
]


def seed_assets(conn: psycopg.Connection) -> None:
    """Inserts representative assets and their aliases if a row with the
    same (name, vendor, version) doesn't already exist; skips it otherwise.
    Safe to call repeatedly -- running it twice never creates duplicates.
    """
    for asset in _SEED_ASSETS:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM assets WHERE name = %s AND vendor = %s AND version = %s",
                (asset["name"], asset["vendor"], asset["version"]),
            )
            if cur.fetchone() is not None:
                continue

            cur.execute(
                """
                INSERT INTO assets (name, vendor, product, version, owner_email, environment, criticality)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    asset["name"],
                    asset["vendor"],
                    asset["product"],
                    asset["version"],
                    asset["owner_email"],
                    asset["environment"],
                    asset["criticality"],
                ),
            )
            asset_id = cur.fetchone()[0]

            for alias_type, alias_value in asset["aliases"]:
                cur.execute(
                    "INSERT INTO asset_aliases (asset_id, alias_type, alias_value) VALUES (%s, %s, %s)",
                    (asset_id, alias_type, alias_value),
                )
        conn.commit()
