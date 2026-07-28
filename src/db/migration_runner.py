"""SQL migration runner: applies pending migrations in ascending filename order."""

import sys
from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


class MigrationError(Exception):
    """Raised when a migration file fails to apply."""


def _ensure_schema_migrations_table(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
    conn.commit()


def _applied_filenames(conn: psycopg.Connection) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT filename FROM schema_migrations")
        return {row[0] for row in cur.fetchall()}


def _migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def run_migrations(database_url: str) -> None:
    """Apply all pending migrations from MIGRATIONS_DIR in ascending filename order.

    Raises MigrationError on the first failing statement and applies no
    subsequent migration files. Running against a fully-migrated database
    is a no-op.
    """
    with psycopg.connect(database_url) as conn:
        _ensure_schema_migrations_table(conn)
        applied = _applied_filenames(conn)

        for path in _migration_files():
            if path.name in applied:
                continue

            sql = path.read_text(encoding="utf-8")
            try:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (%s)",
                        (path.name,),
                    )
                conn.commit()
            except psycopg.Error as exc:
                conn.rollback()
                message = f"Migration failed: {path.name}\n{exc}"
                print(message, file=sys.stderr)
                raise MigrationError(message) from exc


def main() -> int:
    from src.config import ConfigError, load_config

    try:
        config = load_config()
    except ConfigError:
        return 1

    try:
        run_migrations(config.database_url)
    except MigrationError:
        return 1

    print("Migrations applied successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
