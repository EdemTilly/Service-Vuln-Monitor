"""Unit tests for the Full Disclosure normalizer."""

from datetime import datetime, timezone

from src.normalizer.full_disclosure import normalize_full_disclosure

_RAW_PAYLOAD = {
    "url": "https://seclists.org/fulldisclosure/2026/Jul/0",
    "subject": "Zig std.http chunked reader integer overflow -> unauthenticated remote DoS",
    "author_date": "Agent Spooky's Fun Parade via Fulldisclosure (Jul 02)",
    "html": (
        "<html><body><nav><a href='/'>Home</a></nav>"
        "<h1>Zig std.http chunked reader integer overflow</h1>"
        "<b>From</b>: someone &lt;a () b com&gt;<br>"
        "<pre>Full advisory text goes here.\nSecond line.</pre>"
        "</body></html>"
    ),
}


def test_normalize_full_disclosure_maps_basic_fields():
    finding = normalize_full_disclosure(_RAW_PAYLOAD)

    assert finding.source == "full_disclosure"
    assert finding.external_id == "2026/Jul/0"
    assert finding.title == "Zig std.http chunked reader integer overflow -> unauthenticated remote DoS"


def test_normalize_full_disclosure_always_unknown_severity_no_affected_products():
    finding = normalize_full_disclosure(_RAW_PAYLOAD)
    assert finding.severity == "Unknown"
    assert finding.cvss_score is None
    assert finding.affected_products == []
    assert finding.updated_at is None


def test_normalize_full_disclosure_strips_tags_and_unescapes_entities():
    finding = normalize_full_disclosure(_RAW_PAYLOAD)
    assert "<html>" not in finding.description
    assert "<pre>" not in finding.description
    assert "<b>" not in finding.description
    assert "Full advisory text goes here." in finding.description
    # &lt;/&gt; entities unescape to literal angle brackets -- this is real
    # content (an email address), not a leftover tag.
    assert "someone <a () b com>" in finding.description


def test_normalize_full_disclosure_derives_date_from_url_and_author_date():
    finding = normalize_full_disclosure(_RAW_PAYLOAD)
    assert finding.published_at == datetime(2026, 7, 2, tzinfo=timezone.utc)


def test_normalize_full_disclosure_defaults_day_when_unparseable():
    payload = {**_RAW_PAYLOAD, "author_date": "no date fragment here"}
    finding = normalize_full_disclosure(payload)
    assert finding.published_at == datetime(2026, 7, 1, tzinfo=timezone.utc)
