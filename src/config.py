"""Configuration loader and validation for the vulnerability monitor."""

import os
import sys
from dataclasses import dataclass
from typing import Optional


class ConfigError(Exception):
    """Raised when configuration is invalid."""

    pass


@dataclass(frozen=True)
class AppConfig:
    """Application configuration from environment variables."""

    database_url: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_from: str
    scrape_interval_hours: int
    scraper_lock_id: int
    alert_max_attempts: int


def load_config() -> AppConfig:
    """
    Load and validate application configuration from environment variables.

    Returns:
        AppConfig: Validated configuration object

    Raises:
        ConfigError: If any required environment variable is missing or invalid
    """
    errors = []

    # Helper function to get and strip environment variable
    def get_env(key: str) -> Optional[str]:
        value = os.getenv(key)
        if value is not None:
            # Treat whitespace-only strings as empty
            value = value.strip()
            if not value:
                return None
        return value

    # Validate required string fields
    database_url = get_env("DATABASE_URL")
    if not database_url:
        errors.append("DATABASE_URL: required, non-empty")

    smtp_host = get_env("SMTP_HOST")
    if not smtp_host:
        errors.append("SMTP_HOST: required, non-empty")

    smtp_username = get_env("SMTP_USERNAME")
    if not smtp_username:
        errors.append("SMTP_USERNAME: required, non-empty")

    smtp_password = get_env("SMTP_PASSWORD")
    if not smtp_password:
        errors.append("SMTP_PASSWORD: required, non-empty")

    smtp_from = get_env("SMTP_FROM")
    if not smtp_from:
        errors.append("SMTP_FROM: required, non-empty")

    # Validate SMTP_PORT (integer, 1–65535)
    smtp_port: Optional[int] = None
    smtp_port_str = get_env("SMTP_PORT")
    if not smtp_port_str:
        errors.append("SMTP_PORT: required")
    else:
        try:
            smtp_port = int(smtp_port_str)
            if smtp_port < 1 or smtp_port > 65535:
                errors.append(
                    f"SMTP_PORT: must be between 1 and 65535, got {smtp_port}"
                )
        except ValueError:
            errors.append(f"SMTP_PORT: must be an integer, got '{smtp_port_str}'")

    # Validate SCRAPE_INTERVAL_HOURS (integer, 1–24)
    scrape_interval_hours: Optional[int] = None
    scrape_interval_str = get_env("SCRAPE_INTERVAL_HOURS")
    if not scrape_interval_str:
        errors.append("SCRAPE_INTERVAL_HOURS: required")
    else:
        try:
            scrape_interval_hours = int(scrape_interval_str)
            if scrape_interval_hours < 1 or scrape_interval_hours > 24:
                errors.append(
                    f"SCRAPE_INTERVAL_HOURS: must be between 1 and 24, got {scrape_interval_hours}"
                )
        except ValueError:
            errors.append(
                f"SCRAPE_INTERVAL_HOURS: must be an integer, got '{scrape_interval_str}'"
            )

    # Validate SCRAPER_LOCK_ID (integer, non-zero)
    scraper_lock_id: Optional[int] = None
    scraper_lock_id_str = get_env("SCRAPER_LOCK_ID")
    if not scraper_lock_id_str:
        errors.append("SCRAPER_LOCK_ID: required")
    else:
        try:
            scraper_lock_id = int(scraper_lock_id_str)
            if scraper_lock_id == 0:
                errors.append("SCRAPER_LOCK_ID: must be non-zero")
        except ValueError:
            errors.append(
                f"SCRAPER_LOCK_ID: must be an integer, got '{scraper_lock_id_str}'"
            )

    # Validate ALERT_MAX_ATTEMPTS (integer, >= 1)
    alert_max_attempts: Optional[int] = None
    alert_max_attempts_str = get_env("ALERT_MAX_ATTEMPTS")
    if not alert_max_attempts_str:
        errors.append("ALERT_MAX_ATTEMPTS: required")
    else:
        try:
            alert_max_attempts = int(alert_max_attempts_str)
            if alert_max_attempts < 1:
                errors.append(
                    f"ALERT_MAX_ATTEMPTS: must be >= 1, got {alert_max_attempts}"
                )
        except ValueError:
            errors.append(
                f"ALERT_MAX_ATTEMPTS: must be an integer, got '{alert_max_attempts_str}'"
            )

    # If there are validation errors, collect them and raise
    if errors:
        error_message = "Configuration validation failed:\n" + "\n".join(
            f"  - {err}" for err in errors
        )
        print(error_message, file=sys.stderr)
        raise ConfigError(error_message)

    # All values are valid; return the config
    return AppConfig(
        database_url=database_url,
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        smtp_username=smtp_username,
        smtp_password=smtp_password,
        smtp_from=smtp_from,
        scrape_interval_hours=scrape_interval_hours,
        scraper_lock_id=scraper_lock_id,
        alert_max_attempts=alert_max_attempts,
    )
