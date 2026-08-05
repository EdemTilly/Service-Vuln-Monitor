"""Property tests for the normalizer: schema uniformity and round-trip."""

from hypothesis import given, settings

from src.normalizer import normalize
from src.normalizer.models import VALID_SEVERITIES, NormalizedFinding
from tests.strategies import raw_findings_from_any_source, valid_raw_findings


# Feature: vulnerability-monitor, Property 3: Normalisation schema uniformity
@given(raw_findings_from_any_source())
@settings(max_examples=100)
def test_normalization_schema_uniformity(record):
    finding = normalize(record)

    assert finding.severity in VALID_SEVERITIES
    assert finding.external_id != ""

    if record["source"] == "nvd":
        configurations = record["raw_payload"].get("configurations", [])
        expected_cpes = {
            cpe_match["criteria"]
            for config in configurations
            for node in config.get("nodes", [])
            for cpe_match in node.get("cpeMatch", [])
            if cpe_match.get("vulnerable")
        }
        actual_cpes = {p.cpe for p in finding.affected_products}
        assert expected_cpes == actual_cpes


# Feature: vulnerability-monitor, Property 4: Normalisation round-trip
@given(valid_raw_findings())
@settings(max_examples=100)
def test_normalization_round_trip(record):
    finding = normalize(record)
    round_tripped = NormalizedFinding.from_json(finding.to_json())
    assert finding == round_tripped
