"""Unit tests for is_version_in_range: boundary values, unparseable
strings, empty ranges, and pre-release version handling."""

import pytest

from src.matching.version_ranges import is_version_in_range


@pytest.mark.parametrize(
    "version, version_range, expected",
    [
        # Exact match
        ("1.2.3", "1.2.3", True),
        ("1.2.3", "1.2.4", False),
        # Less than (exclusive boundary)
        ("2.6.9", "< 2.7.0", True),
        ("2.7.0", "< 2.7.0", False),
        ("2.7.1", "< 2.7.0", False),
        # Less than or equal (inclusive boundary)
        ("2.7.0", "<= 2.7.0", True),
        ("2.7.1", "<= 2.7.0", False),
        # Greater than (exclusive boundary)
        ("2.7.1", "> 2.7.0", True),
        ("2.7.0", "> 2.7.0", False),
        # Greater than or equal (inclusive boundary)
        ("2.7.0", ">= 2.7.0", True),
        ("2.6.9", ">= 2.7.0", False),
        # Closed range (inclusive both ends)
        ("2.0.1", "2.0.1 – 2.3.1", True),
        ("2.3.1", "2.0.1 – 2.3.1", True),
        ("2.2.0", "2.0.1 – 2.3.1", True),
        ("2.0.0", "2.0.1 – 2.3.1", False),
        ("2.3.2", "2.0.1 – 2.3.1", False),
    ],
)
def test_version_ranges(version, version_range, expected):
    assert is_version_in_range(version, version_range) is expected


def test_unparseable_version_returns_false():
    assert is_version_in_range("not-a-version!!", "< 2.7.0") is False


def test_unparseable_range_bound_returns_false():
    assert is_version_in_range("1.0.0", "< not-a-version!!") is False


def test_empty_range_returns_false():
    assert is_version_in_range("1.0.0", "") is False
    assert is_version_in_range("1.0.0", "   ") is False


def test_prerelease_version_strings():
    # packaging.version normalizes "beta9" to "b9" and orders it before the
    # final release, per PEP 440 pre-release ordering.
    assert is_version_in_range("2.0-beta9", "< 2.0") is True
    assert is_version_in_range("2.0", "< 2.0-beta9") is False


def test_closed_range_does_not_misparse_prerelease_hyphen():
    # A plain hyphen inside a version string (pre-release marker) must not
    # be mistaken for the closed-range separator, which is an en dash.
    assert is_version_in_range("1.0.0-beta", "1.0.0-beta") is True
