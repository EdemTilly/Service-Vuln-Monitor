"""Pytest configuration and shared fixtures.

Note: most existing integration test files predate this conftest and set
up their own connection/cleanup inline rather than using db_conn -- that
was a deliberate choice not to mass-refactor ~20 already-passing test
files for marginal benefit this late in the build. New tests (Task 14
onward) use these shared fixtures.
"""

import os
import socket

import psycopg
import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult
from hypothesis import settings

from src.db.migration_runner import run_migrations

settings.register_profile("default", max_examples=100)
settings.load_profile("default")

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://vuln_monitor:vuln_monitor@localhost:5432/vuln_monitor",
)


@pytest.fixture
def db_conn():
    """A connection to a fully-migrated database, for integration tests."""
    run_migrations(DATABASE_URL)
    connection = psycopg.connect(DATABASE_URL)
    yield connection
    connection.close()


class _CapturingHandler:
    """aiosmtpd Handler that records every delivered message instead of
    actually relaying it."""

    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(
            {
                "mail_from": envelope.mail_from,
                "rcpt_tos": envelope.rcpt_tos,
                "content": envelope.content.decode("utf-8", errors="replace"),
            }
        )
        return "250 Message accepted for delivery"


def _authenticator(server, session, envelope, mechanism, auth_data):
    return AuthResult(success=True)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


@pytest.fixture
def smtp_server():
    """A real fake SMTP server (aiosmtpd), running in a background thread
    for the duration of the test. Yields (handler, port) -- handler.messages
    accumulates every delivered message; port is what to point SmtpClient at.
    """
    handler = _CapturingHandler()
    port = _free_port()
    controller = Controller(
        handler,
        hostname="localhost",
        port=port,
        auth_required=True,
        auth_require_tls=False,
        authenticator=_authenticator,
    )
    controller.start()
    yield handler, port
    controller.stop()
