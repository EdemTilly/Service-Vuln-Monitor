"""SMTP client for alert email delivery."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from src.config import AppConfig


class SmtpDeliveryError(Exception):
    """Raised when an alert email cannot be delivered, for any reason:
    connection failure, authentication failure, or send failure."""


class SmtpClient:
    """Sends alert emails via SMTP using credentials from AppConfig."""

    def __init__(self, config: AppConfig):
        self._config = config

    def send_email(self, recipient_email: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self._config.smtp_from
        message["To"] = recipient_email
        message["Subject"] = subject
        message.set_content(body)

        try:
            with smtplib.SMTP(self._config.smtp_host, self._config.smtp_port, timeout=30) as smtp:
                smtp.login(self._config.smtp_username, self._config.smtp_password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            raise SmtpDeliveryError(
                f"failed to send email to {recipient_email}: {exc}"
            ) from exc
