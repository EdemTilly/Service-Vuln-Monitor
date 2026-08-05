"""Unit tests for SmtpClient, using a real fake local SMTP server (aiosmtpd)
rather than mocking smtplib directly -- exercises the actual SMTP protocol
exchange, not just that certain methods were called."""

import socket

import pytest
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult

from src.alerts.smtp_client import SmtpClient, SmtpDeliveryError
from src.config import AppConfig


class _CapturingHandler:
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


def _config(port: int) -> AppConfig:
    return AppConfig(
        database_url="postgresql://x/x",
        smtp_host="localhost",
        smtp_port=port,
        smtp_username="testuser",
        smtp_password="testpass",
        smtp_from="alerts@example.com",
        scrape_interval_hours=6,
        scraper_lock_id=1,
        alert_max_attempts=5,
    )


def test_send_email_delivers_message(smtp_server):
    handler, port = smtp_server
    client = SmtpClient(_config(port))

    client.send_email("recipient@example.com", "Test Subject", "Test body text")

    assert len(handler.messages) == 1
    message = handler.messages[0]
    assert message["mail_from"] == "alerts@example.com"
    assert message["rcpt_tos"] == ["recipient@example.com"]
    assert "Test Subject" in message["content"]
    assert "Test body text" in message["content"]


def test_send_email_raises_on_connection_failure():
    # Nothing listens on this port -> connection refused.
    client = SmtpClient(_config(1))

    with pytest.raises(SmtpDeliveryError):
        client.send_email("recipient@example.com", "Subject", "Body")
