"""PostgreSQL connection helpers."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import Connection


def open_connection(database_url: str) -> Connection:
    """Open a PostgreSQL connection using a validated database URL."""
    if not database_url or not database_url.strip():
        raise ValueError("database_url must be non-empty")
    return psycopg.connect(database_url)


@contextmanager
def database_connection(database_url: str) -> Iterator[Connection]:
    """Yield a connection and always close it when the context exits."""
    connection = open_connection(database_url)
    try:
        yield connection
    finally:
        connection.close()

