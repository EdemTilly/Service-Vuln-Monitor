"""Unit tests for the normalize() dispatcher."""

import pytest

from src.normalizer import NormalizationError, normalize


def test_normalize_dispatches_nvd():
    record = {
        "source": "nvd",
        "external_id": "CVE-2099-0001",
        "raw_payload": {"id": "CVE-2099-0001", "descriptions": [], "metrics": {}, "configurations": []},
        "payload_hash": "",
    }
    finding = normalize(record)
    assert finding.source == "nvd"
    assert finding.external_id == "CVE-2099-0001"


def test_normalize_dispatches_exploitdb():
    record = {
        "source": "exploitdb",
        "external_id": "1",
        "raw_payload": {
            "id": "1",
            "description": "Some exploit",
            "date_published": "",
            "author": "",
            "type": "",
            "platform": "",
            "date_updated": "",
            "codes": "",
        },
        "payload_hash": "",
    }
    finding = normalize(record)
    assert finding.source == "exploitdb"


def test_normalize_dispatches_full_disclosure():
    record = {
        "source": "full_disclosure",
        "external_id": "2026/Jul/0",
        "raw_payload": {
            "url": "https://seclists.org/fulldisclosure/2026/Jul/0",
            "subject": "Some advisory",
            "author_date": "Someone (Jul 02)",
            "html": "<html><body>text</body></html>",
        },
        "payload_hash": "",
    }
    finding = normalize(record)
    assert finding.source == "full_disclosure"


def test_normalize_raises_for_unknown_source():
    record = {"source": "unknown_source", "external_id": "x", "raw_payload": {}, "payload_hash": ""}
    with pytest.raises(NormalizationError, match="no normalizer registered"):
        normalize(record)


def test_normalize_wraps_underlying_errors():
    # nvd normalizer requires raw_payload["id"] -- omit it to trigger a KeyError.
    record = {"source": "nvd", "external_id": "x", "raw_payload": {}, "payload_hash": ""}
    with pytest.raises(NormalizationError, match="failed to normalize nvd record"):
        normalize(record)
