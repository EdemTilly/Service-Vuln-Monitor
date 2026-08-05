"""Alert worker entry point: runs migrations, then polls claim_and_send()
continuously."""

from __future__ import annotations

import sys
import time

import psycopg

from src.alerts.smtp_client import SmtpClient
from src.alerts.worker import claim_and_send
from src.config import AppConfig, ConfigError, load_config
from src.db.migration_runner import MigrationError, run_migrations

# How long to sleep after a poll that found nothing to send, before
# checking again. Only applies when idle -- a poll that processes jobs
# loops again immediately, so delivery stays responsive under load.
_IDLE_POLL_INTERVAL_SECONDS = 5


def run_forever(
    conn: psycopg.Connection,
    smtp_client: SmtpClient,
    config: AppConfig,
    iterations: int | None = None,
) -> None:
    """Polls claim_and_send() continuously. iterations bounds the loop for
    testing (None means run forever, as in production)."""
    count = 0
    while iterations is None or count < iterations:
        processed = claim_and_send(conn, smtp_client, config)
        count += 1
        if processed == 0 and (iterations is None or count < iterations):
            time.sleep(_IDLE_POLL_INTERVAL_SECONDS)


def main() -> int:
    try:
        config = load_config()
    except ConfigError:
        return 1

    try:
        run_migrations(config.database_url)
    except MigrationError:
        return 1

    conn = psycopg.connect(config.database_url)
    try:
        run_forever(conn, SmtpClient(config), config)
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
