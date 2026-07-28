"""Unit tests for configuration loader."""

import os
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.config import AppConfig, ConfigError, load_config


@pytest.fixture
def clean_env(monkeypatch):
    """Remove all environment variables related to config before each test."""
    env_keys = [
        "DATABASE_URL",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        "SCRAPE_INTERVAL_HOURS",
        "SCRAPER_LOCK_ID",
        "ALERT_MAX_ATTEMPTS",
    ]
    for key in env_keys:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def valid_env(monkeypatch, clean_env):
    """Provide a valid environment for testing."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost/vuln_monitor")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "test_user")
    monkeypatch.setenv("SMTP_PASSWORD", "test_password")
    monkeypatch.setenv("SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "6")
    monkeypatch.setenv("SCRAPER_LOCK_ID", "12345")
    monkeypatch.setenv("ALERT_MAX_ATTEMPTS", "5")


def test_valid_config_loads_successfully(valid_env):
    """Test that a valid configuration loads without errors."""
    config = load_config()
    assert isinstance(config, AppConfig)
    assert config.database_url == "postgresql://user:pass@localhost/vuln_monitor"
    assert config.smtp_host == "smtp.example.com"
    assert config.smtp_port == 587
    assert config.smtp_username == "test_user"
    assert config.smtp_password == "test_password"
    assert config.smtp_from == "alerts@example.com"
    assert config.scrape_interval_hours == 6
    assert config.scraper_lock_id == 12345
    assert config.alert_max_attempts == 5


def test_config_is_frozen(valid_env):
    """Test that AppConfig is frozen and cannot be modified."""
    config = load_config()
    with pytest.raises(AttributeError):
        config.smtp_port = 999


def test_missing_database_url_raises_error(clean_env, monkeypatch):
    """Test that missing DATABASE_URL raises ConfigError."""
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "test_user")
    monkeypatch.setenv("SMTP_PASSWORD", "test_password")
    monkeypatch.setenv("SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "6")
    monkeypatch.setenv("SCRAPER_LOCK_ID", "12345")
    monkeypatch.setenv("ALERT_MAX_ATTEMPTS", "5")

    with pytest.raises(ConfigError) as exc_info:
        load_config()
    assert "DATABASE_URL" in str(exc_info.value)


def test_missing_multiple_variables_raises_error(clean_env):
    """Test that missing multiple variables are all reported."""
    # Set only one valid variable; all others are missing
    os.environ["DATABASE_URL"] = "postgresql://localhost/test"

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    error_msg = str(exc_info.value)
    assert "SMTP_HOST" in error_msg
    assert "SMTP_PORT" in error_msg
    assert "SMTP_USERNAME" in error_msg
    assert "SMTP_PASSWORD" in error_msg
    assert "SMTP_FROM" in error_msg
    assert "SCRAPE_INTERVAL_HOURS" in error_msg
    assert "SCRAPER_LOCK_ID" in error_msg
    assert "ALERT_MAX_ATTEMPTS" in error_msg


def test_whitespace_only_values_are_invalid(clean_env, monkeypatch):
    """Test that whitespace-only strings are treated as empty."""
    monkeypatch.setenv("DATABASE_URL", "   ")
    monkeypatch.setenv("SMTP_HOST", "\t")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USERNAME", "test_user")
    monkeypatch.setenv("SMTP_PASSWORD", "test_password")
    monkeypatch.setenv("SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "6")
    monkeypatch.setenv("SCRAPER_LOCK_ID", "12345")
    monkeypatch.setenv("ALERT_MAX_ATTEMPTS", "5")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    error_msg = str(exc_info.value)
    assert "DATABASE_URL" in error_msg
    assert "SMTP_HOST" in error_msg


def test_smtp_port_invalid_range_too_low(valid_env, monkeypatch):
    """Test that SMTP_PORT < 1 is rejected."""
    monkeypatch.setenv("SMTP_PORT", "0")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SMTP_PORT" in str(exc_info.value)


def test_smtp_port_invalid_range_too_high(valid_env, monkeypatch):
    """Test that SMTP_PORT > 65535 is rejected."""
    monkeypatch.setenv("SMTP_PORT", "65536")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SMTP_PORT" in str(exc_info.value)


def test_smtp_port_not_integer(valid_env, monkeypatch):
    """Test that non-integer SMTP_PORT is rejected."""
    monkeypatch.setenv("SMTP_PORT", "not-a-number")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SMTP_PORT" in str(exc_info.value)


def test_scrape_interval_hours_invalid_range_too_low(valid_env, monkeypatch):
    """Test that SCRAPE_INTERVAL_HOURS < 1 is rejected."""
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "0")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SCRAPE_INTERVAL_HOURS" in str(exc_info.value)


def test_scrape_interval_hours_invalid_range_too_high(valid_env, monkeypatch):
    """Test that SCRAPE_INTERVAL_HOURS > 24 is rejected."""
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "25")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SCRAPE_INTERVAL_HOURS" in str(exc_info.value)


def test_scraper_lock_id_cannot_be_zero(valid_env, monkeypatch):
    """Test that SCRAPER_LOCK_ID cannot be zero."""
    monkeypatch.setenv("SCRAPER_LOCK_ID", "0")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "SCRAPER_LOCK_ID" in str(exc_info.value)


def test_scraper_lock_id_can_be_negative(valid_env, monkeypatch):
    """Test that SCRAPER_LOCK_ID can be negative (non-zero is the only requirement)."""
    monkeypatch.setenv("SCRAPER_LOCK_ID", "-999")

    config = load_config()
    assert config.scraper_lock_id == -999


def test_alert_max_attempts_invalid_range(valid_env, monkeypatch):
    """Test that ALERT_MAX_ATTEMPTS < 1 is rejected."""
    monkeypatch.setenv("ALERT_MAX_ATTEMPTS", "0")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "ALERT_MAX_ATTEMPTS" in str(exc_info.value)


def test_alert_max_attempts_not_integer(valid_env, monkeypatch):
    """Test that non-integer ALERT_MAX_ATTEMPTS is rejected."""
    monkeypatch.setenv("ALERT_MAX_ATTEMPTS", "5.5")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    assert "ALERT_MAX_ATTEMPTS" in str(exc_info.value)


def test_error_message_includes_invalid_variable_names(clean_env, monkeypatch):
    """Test that error message includes all invalid variable names."""
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SMTP_PORT", "invalid")
    monkeypatch.setenv("SCRAPE_INTERVAL_HOURS", "99")

    with pytest.raises(ConfigError) as exc_info:
        load_config()

    error_msg = str(exc_info.value)
    assert "DATABASE_URL" in error_msg
    assert "SMTP_PORT" in error_msg
    assert "SCRAPE_INTERVAL_HOURS" in error_msg


# --- Property 15: Config validation rejects all invalid startup inputs ---

_ENV_VARS = [
    "DATABASE_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SCRAPE_INTERVAL_HOURS",
    "SCRAPER_LOCK_ID",
    "ALERT_MAX_ATTEMPTS",
]

_VALID_VALUES = {
    "DATABASE_URL": "postgresql://user:pass@localhost/vuln_monitor",
    "SMTP_HOST": "smtp.example.com",
    "SMTP_PORT": "587",
    "SMTP_USERNAME": "test_user",
    "SMTP_PASSWORD": "test_password",
    "SMTP_FROM": "alerts@example.com",
    "SCRAPE_INTERVAL_HOURS": "6",
    "SCRAPER_LOCK_ID": "12345",
    "ALERT_MAX_ATTEMPTS": "5",
}

# Extra invalid strings specific to each numeric variable's valid range.
_NUMERIC_INVALID_EXTRAS = {
    "SMTP_PORT": ["0", "65536", "-1", "not-a-number"],
    "SCRAPE_INTERVAL_HOURS": ["0", "25", "not-a-number"],
    "SCRAPER_LOCK_ID": ["0", "not-a-number"],
    "ALERT_MAX_ATTEMPTS": ["0", "-3", "not-a-number"],
}


def _invalid_value_strategy(name: str):
    # st.none() stands for "leave the variable unset" (missing).
    options = [st.none(), st.just(""), st.just("   ")]
    for extra in _NUMERIC_INVALID_EXTRAS.get(name, []):
        options.append(st.just(extra))
    return st.one_of(options)


@st.composite
def _env_scenarios(draw):
    """Generate a scenario where a random non-empty subset of variables are
    broken (missing / empty / whitespace / out-of-range) and the rest are valid."""
    invalid_mask = draw(
        st.lists(st.booleans(), min_size=len(_ENV_VARS), max_size=len(_ENV_VARS))
    )
    if not any(invalid_mask):
        forced_index = draw(st.integers(min_value=0, max_value=len(_ENV_VARS) - 1))
        invalid_mask[forced_index] = True

    env: dict[str, str] = {}
    invalid_names: list[str] = []
    for name, is_invalid in zip(_ENV_VARS, invalid_mask):
        if is_invalid:
            value = draw(_invalid_value_strategy(name))
            invalid_names.append(name)
            if value is not None:
                env[name] = value
        else:
            env[name] = _VALID_VALUES[name]
    return env, invalid_names


# Feature: vulnerability-monitor, Property 15: Config validation rejects all invalid startup inputs
@given(_env_scenarios())
@settings(max_examples=100)
def test_config_validation_rejects_all_invalid_combinations(scenario):
    env, invalid_names = scenario
    original = {name: os.environ.get(name) for name in _ENV_VARS}
    try:
        for name in _ENV_VARS:
            if name in env:
                os.environ[name] = env[name]
            else:
                os.environ.pop(name, None)

        with pytest.raises(ConfigError) as exc_info:
            load_config()

        error_message = str(exc_info.value)
        for name in invalid_names:
            assert name in error_message, (
                f"expected '{name}' to be named in error message for scenario {env}"
            )
    finally:
        for name, value in original.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
