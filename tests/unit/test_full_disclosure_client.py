"""Unit tests for the Full Disclosure source client, using mocked HTTP responses.

The month-index fixture below is a real excerpt of seclists.org's actual
markup (view-source verified against the live site on 2026-07-31), so the
index-parsing regex is tested against ground truth. The individual message
page is a synthetic placeholder, since that page's real structure has not
yet been independently verified -- see FullDisclosureClient's docstring.
"""

import responses

from src.sources.full_disclosure import (
    FullDisclosureClient,
    _canonical_hash,
    _external_id_from_url,
    current_month_url,
)

MONTH_URL = "https://seclists.org/fulldisclosure/2026/Jul/"

# Real excerpt from seclists.org/fulldisclosure/2026/Jul/ (view-source verified).
_INDEX_HTML = """
<hr id="begin">
<ul class="thread">
<li><a name="0" href="0">Zig std.http chunked reader integer overflow -&gt;\tunauthenticated remote DoS</a> <em>Agent Spooky&apos;s Fun Parade via Fulldisclosure (Jul 02)</em></li>
<li><a name="1" href="1">Certified Asterisk Security Release certified-20.7-cert11</a> <em>Asterisk Development Team via Fulldisclosure (Jul 02)</em></li>
<li><a name="9" href="9">[KIS-2026-12] Control Web Panel &lt;= 0.9.8.1224 (userRes) SQL\tInjection Vulnerability</a> <em>Egidio Romano (Jul 02)</em></li>
</ul>
"""

_MESSAGE_HTML = "<html><body>placeholder message page</body></html>"


def _mock_month_and_messages():
    responses.add(responses.GET, MONTH_URL, body=_INDEX_HTML, status=200)
    for message_id in ("0", "1", "9"):
        responses.add(
            responses.GET, MONTH_URL + message_id, body=_MESSAGE_HTML, status=200
        )


@responses.activate
def test_fetch_parses_real_index_markup_into_records():
    _mock_month_and_messages()

    records = FullDisclosureClient(month_urls=[MONTH_URL]).fetch()

    assert len(records) == 3
    assert {r["external_id"] for r in records} == {
        "2026/Jul/0",
        "2026/Jul/1",
        "2026/Jul/9",
    }
    for record in records:
        assert record["source"] == "full_disclosure"
        assert record["payload_hash"] == _canonical_hash(record["raw_payload"])
        assert record["raw_payload"]["html"] == _MESSAGE_HTML


@responses.activate
def test_fetch_unescapes_html_entities_in_subject():
    _mock_month_and_messages()

    records = FullDisclosureClient(month_urls=[MONTH_URL]).fetch()

    subjects = {r["raw_payload"]["subject"] for r in records}
    assert "Zig std.http chunked reader integer overflow ->\tunauthenticated remote DoS" in subjects
    assert any("<= 0.9.8.1224" in s for s in subjects)


def test_external_id_from_url():
    assert (
        _external_id_from_url("https://seclists.org/fulldisclosure/2026/Jul/0")
        == "2026/Jul/0"
    )


def test_current_month_url_shape():
    url = current_month_url()
    assert url.startswith("https://seclists.org/fulldisclosure/")
    assert url.endswith("/")
