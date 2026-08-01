"""Unit tests for the NVD source client, using mocked HTTP responses."""

from datetime import datetime, timezone

import responses

from src.sources.nvd import NVD_API_URL, NvdClient, _canonical_hash


def _cve(cve_id: str) -> dict:
    return {"id": cve_id, "descriptions": [{"lang": "en", "value": f"{cve_id} description"}]}


@responses.activate
def test_fetch_single_page_maps_records_correctly():
    responses.add(
        responses.GET,
        NVD_API_URL,
        json={
            "resultsPerPage": 2,
            "startIndex": 0,
            "totalResults": 2,
            "vulnerabilities": [{"cve": _cve("CVE-2024-0001")}, {"cve": _cve("CVE-2024-0002")}],
        },
        status=200,
    )

    records = NvdClient().fetch()

    assert len(records) == 2
    assert {r["external_id"] for r in records} == {"CVE-2024-0001", "CVE-2024-0002"}
    for record in records:
        assert record["source"] == "nvd"
        assert record["payload_hash"] == _canonical_hash(record["raw_payload"])


@responses.activate
def test_fetch_paginates_until_total_results_reached():
    responses.add(
        responses.GET,
        NVD_API_URL,
        json={
            "resultsPerPage": 1,
            "startIndex": 0,
            "totalResults": 2,
            "vulnerabilities": [{"cve": _cve("CVE-2024-0001")}],
        },
        status=200,
    )
    responses.add(
        responses.GET,
        NVD_API_URL,
        json={
            "resultsPerPage": 1,
            "startIndex": 1,
            "totalResults": 2,
            "vulnerabilities": [{"cve": _cve("CVE-2024-0002")}],
        },
        status=200,
    )

    records = NvdClient().fetch()

    assert len(responses.calls) == 2
    assert [r["external_id"] for r in records] == ["CVE-2024-0001", "CVE-2024-0002"]


@responses.activate
def test_fetch_with_since_sends_mod_date_params():
    responses.add(
        responses.GET,
        NVD_API_URL,
        json={"resultsPerPage": 0, "startIndex": 0, "totalResults": 0, "vulnerabilities": []},
        status=200,
    )

    since = datetime(2026, 1, 1, tzinfo=timezone.utc)
    NvdClient(since=since).fetch()

    request_url = responses.calls[0].request.url
    assert "modStartDate=2026-01-01" in request_url
    assert "modEndDate=" in request_url
