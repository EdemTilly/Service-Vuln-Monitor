"""Scraper entry point: runs migrations, then loops run_scrape_cycle()
every SCRAPE_INTERVAL_HOURS."""

from __future__ import annotations

import sys
import time

import psycopg

from src.config import AppConfig, ConfigError, load_config
from src.db.migration_runner import MigrationError, run_migrations
from src.scraper.orchestrator import run_scrape_cycle
from src.sources.base import SourceClient
from src.sources.exploitdb import ExploitDbClient
from src.sources.full_disclosure import FullDisclosureClient
from src.sources.nvd import NvdClient


def _build_source_clients() -> dict[str, SourceClient]:
    return {
        "nvd": NvdClient(),
        "exploitdb": ExploitDbClient(),
        "full_disclosure": FullDisclosureClient(),
    }


def run_forever(
    conn: psycopg.Connection,
    source_clients: dict[str, SourceClient],
    config: AppConfig,
    iterations: int | None = None,
) -> None:
    """Runs run_scrape_cycle() immediately, then every
    SCRAPE_INTERVAL_HOURS thereafter. iterations bounds the loop for
    testing (None means run forever, as in production).
    """
    count = 0
    while iterations is None or count < iterations:
        run_scrape_cycle(conn, source_clients, config)
        count += 1
        if iterations is None or count < iterations:
            time.sleep(config.scrape_interval_hours * 3600)


def main() -> int:
    # --once: run a single scrape cycle and exit, rather than looping
    # forever. Needed for Kubernetes CronJob-style deployment, where the
    # scheduler itself (not this process) is what re-triggers the scraper
    # on a schedule -- each pod is expected to do one cycle and complete.
    iterations = 1 if "--once" in sys.argv[1:] else None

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
        run_forever(conn, _build_source_clients(), config, iterations=iterations)
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
