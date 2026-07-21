"""Unit tests for PostgreSQL connection helpers."""

from unittest.mock import Mock, patch

import pytest

from src.db.connection import database_connection, open_connection


def test_open_connection_uses_database_url():
    connection = Mock()
    with patch("src.db.connection.psycopg.connect", return_value=connection) as connect:
        result = open_connection("postgresql://localhost/vuln_monitor")

    assert result is connection
    connect.assert_called_once_with("postgresql://localhost/vuln_monitor")


@pytest.mark.parametrize("database_url", ["", "   "])
def test_open_connection_rejects_empty_database_url(database_url):
    with pytest.raises(ValueError, match="database_url must be non-empty"):
        open_connection(database_url)


def test_database_connection_always_closes_connection():
    connection = Mock()
    with patch("src.db.connection.open_connection", return_value=connection):
        with pytest.raises(RuntimeError, match="test failure"):
            with database_connection("postgresql://localhost/vuln_monitor") as result:
                assert result is connection
                raise RuntimeError("test failure")

    connection.close.assert_called_once_with()

