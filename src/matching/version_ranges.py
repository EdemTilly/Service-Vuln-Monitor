"""Version range comparison for the matcher's version-inclusion checks."""

from __future__ import annotations

import re

from packaging.version import InvalidVersion, Version

_OPERATOR_RE = re.compile(r"^(<=|>=|<|>)\s*(.+)$")
# En dash only (not a plain hyphen), matching what the normalizers emit --
# a plain "-" would be ambiguous with pre-release version strings like
# "1.0.0-beta".
_CLOSED_RANGE_RE = re.compile(r"^(.+?)\s*–\s*(.+)$")


def _parse(version_str: str) -> Version | None:
    try:
        return Version(version_str)
    except InvalidVersion:
        return None


def is_version_in_range(version: str, version_range: str) -> bool:
    """Returns whether `version` falls within `version_range`.

    Supported syntax: exact ("1.2.3"), "< x", "<= x", "> x", ">= x", and a
    closed range "x – y" (inclusive of both ends, en dash separator).
    Returns False -- never raises -- when either the version or any bound
    in the range can't be parsed; an unparseable string never matches.
    """
    parsed_version = _parse(version)
    if parsed_version is None:
        return False

    version_range = version_range.strip()
    if not version_range:
        return False

    operator_match = _OPERATOR_RE.match(version_range)
    if operator_match:
        operator, bound_str = operator_match.group(1), operator_match.group(2).strip()
        bound = _parse(bound_str)
        if bound is None:
            return False
        if operator == "<":
            return parsed_version < bound
        if operator == "<=":
            return parsed_version <= bound
        if operator == ">":
            return parsed_version > bound
        return parsed_version >= bound  # operator == ">="

    closed_match = _CLOSED_RANGE_RE.match(version_range)
    if closed_match:
        start = _parse(closed_match.group(1).strip())
        end = _parse(closed_match.group(2).strip())
        if start is None or end is None:
            return False
        return start <= parsed_version <= end

    # No operator/range syntax detected -> treat as an exact version match.
    exact = _parse(version_range)
    if exact is None:
        return False
    return parsed_version == exact
