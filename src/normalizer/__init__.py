"""Normalizer dispatcher: routes a raw source record to the correct
source-specific normalizer."""

from __future__ import annotations

from src.normalizer.exploitdb import normalize_exploitdb
from src.normalizer.full_disclosure import normalize_full_disclosure
from src.normalizer.models import NormalizedFinding
from src.normalizer.nvd import normalize_nvd
from src.sources.base import SourceRecord

_NORMALIZERS = {
    "nvd": normalize_nvd,
    "exploitdb": normalize_exploitdb,
    "full_disclosure": normalize_full_disclosure,
}


class NormalizationError(Exception):
    """Raised when a raw record cannot be normalized."""


def normalize(record: SourceRecord) -> NormalizedFinding:
    """Dispatches record to the correct source-specific normalizer by record['source'].

    Any failure -- an unregistered source, or an exception raised by the
    underlying normalizer (e.g. a malformed/unexpected raw_payload shape) --
    is wrapped in a NormalizationError, so callers (the scrape orchestrator,
    Task 12.1) have one exception type to catch regardless of which source
    or failure mode is involved.
    """
    normalizer = _NORMALIZERS.get(record["source"])
    if normalizer is None:
        raise NormalizationError(f"no normalizer registered for source '{record['source']}'")
    try:
        return normalizer(record["raw_payload"])
    except NormalizationError:
        raise
    except Exception as exc:
        raise NormalizationError(
            f"failed to normalize {record['source']} record "
            f"'{record.get('external_id')}': {exc}"
        ) from exc
