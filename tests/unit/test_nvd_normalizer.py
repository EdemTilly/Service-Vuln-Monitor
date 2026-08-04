"""Unit tests for the NVD normalizer, built from a real NVD API response
(CVE-2021-44228 / Log4Shell, fetched live and trimmed to representative
cases: mixed CVSS versions, escaped-colon CPE, a vulnerable=false entry
that must be filtered out, and each version-range shape)."""

from datetime import datetime, timezone
from decimal import Decimal

from src.normalizer.nvd import normalize_nvd

# Trimmed from the real https://services.nvd.nist.gov/rest/json/cves/2.0
# response for CVE-2021-44228, fetched 2026-08-02.
_LOG4SHELL_CVE = {
    "id": "CVE-2021-44228",
    "published": "2021-12-10T10:15:09.143",
    "lastModified": "2026-06-17T04:12:05.460",
    "cisaVulnerabilityName": "Apache Log4j2 Remote Code Execution Vulnerability",
    "descriptions": [
        {
            "lang": "en",
            "value": "Apache Log4j2 2.0-beta9 through 2.15.0 JNDI features "
            "used in configuration, log messages, and parameters do not "
            "protect against attacker controlled LDAP and other JNDI "
            "related endpoints.",
        },
        {"lang": "es", "value": "Las caracteristicas JNDI de Apache Log4j2..."},
    ],
    "metrics": {
        "cvssMetricV31": [
            {
                "source": "nvd@nist.gov",
                "type": "Primary",
                "cvssData": {
                    "version": "3.1",
                    "vectorString": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H",
                    "baseScore": 10.0,
                    "baseSeverity": "CRITICAL",
                },
            },
            {
                "source": "134c704f-9b21-4f2e-91b3-4a467353bcc0",
                "type": "Secondary",
                "cvssData": {
                    "version": "3.1",
                    "baseScore": 10.0,
                    "baseSeverity": "CRITICAL",
                },
            },
        ],
        "cvssMetricV2": [
            {
                "source": "nvd@nist.gov",
                "type": "Primary",
                "cvssData": {"version": "2.0", "baseScore": 9.3},
                "baseSeverity": "HIGH",
            }
        ],
    },
    "configurations": [
        {
            "operator": "AND",
            "nodes": [
                {
                    "operator": "OR",
                    "negate": False,
                    "cpeMatch": [
                        {
                            "vulnerable": True,
                            "criteria": "cpe:2.3:o:siemens:6bk1602-0aa12-0tp0_firmware:*:*:*:*:*:*:*:*",
                            "versionEndExcluding": "2.7.0",
                        }
                    ],
                },
                {
                    "operator": "OR",
                    "negate": False,
                    "cpeMatch": [
                        {
                            "vulnerable": False,
                            "criteria": "cpe:2.3:h:siemens:6bk1602-0aa12-0tp0:-:*:*:*:*:*:*:*",
                        }
                    ],
                },
            ],
        },
        {
            "nodes": [
                {
                    "operator": "OR",
                    "negate": False,
                    "cpeMatch": [
                        {
                            "vulnerable": True,
                            "criteria": "cpe:2.3:a:apache:log4j:*:*:*:*:*:*:*:*",
                            "versionStartIncluding": "2.0.1",
                            "versionEndExcluding": "2.3.1",
                        },
                        {
                            "vulnerable": True,
                            "criteria": "cpe:2.3:a:apache:log4j:2.0:beta9:*:*:*:*:*:*",
                        },
                    ],
                }
            ]
        },
        {
            "nodes": [
                {
                    "operator": "OR",
                    "negate": False,
                    "cpeMatch": [
                        {
                            "vulnerable": True,
                            "criteria": "cpe:2.3:a:cisco:dna_spaces\\:_connector:*:*:*:*:*:*:*:*",
                            "versionEndExcluding": "2.5",
                        }
                    ],
                }
            ]
        },
    ],
}


def test_normalize_nvd_maps_basic_fields():
    finding = normalize_nvd(_LOG4SHELL_CVE)

    assert finding.source == "nvd"
    assert finding.external_id == "CVE-2021-44228"
    assert finding.title == "Apache Log4j2 Remote Code Execution Vulnerability"
    assert finding.description.startswith("Apache Log4j2 2.0-beta9")
    assert finding.severity == "Critical"
    assert finding.cvss_score == Decimal("10.0")
    assert finding.published_at == datetime(2021, 12, 10, 10, 15, 9, 143000, tzinfo=timezone.utc)
    assert finding.updated_at == datetime(2026, 6, 17, 4, 12, 5, 460000, tzinfo=timezone.utc)


def test_normalize_nvd_prefers_v31_over_v2_severity():
    # cvssMetricV2's baseSeverity ("HIGH") must not win over v3.1's ("CRITICAL").
    finding = normalize_nvd(_LOG4SHELL_CVE)
    assert finding.severity == "Critical"
    assert finding.cvss_score == Decimal("10.0")


def test_normalize_nvd_filters_out_vulnerable_false_entries():
    finding = normalize_nvd(_LOG4SHELL_CVE)
    cpes = {p.cpe for p in finding.affected_products}
    assert "cpe:2.3:h:siemens:6bk1602-0aa12-0tp0:-:*:*:*:*:*:*:*" not in cpes
    assert "cpe:2.3:o:siemens:6bk1602-0aa12-0tp0_firmware:*:*:*:*:*:*:*:*" in cpes


def test_normalize_nvd_version_range_shapes():
    finding = normalize_nvd(_LOG4SHELL_CVE)
    by_cpe = {p.cpe: p for p in finding.affected_products}

    # versionEndExcluding only -> "< x"
    assert by_cpe["cpe:2.3:o:siemens:6bk1602-0aa12-0tp0_firmware:*:*:*:*:*:*:*:*"].version_range == "< 2.7.0"

    # versionStartIncluding + versionEndExcluding -> closed range
    assert by_cpe["cpe:2.3:a:apache:log4j:*:*:*:*:*:*:*:*"].version_range == "2.0.1 – 2.3.1"

    # no version fields at all -> None (exact CPE, version pinned in the string itself)
    assert by_cpe["cpe:2.3:a:apache:log4j:2.0:beta9:*:*:*:*:*:*"].version_range is None


def test_normalize_nvd_unescapes_colon_in_cpe_product():
    finding = normalize_nvd(_LOG4SHELL_CVE)
    entry = next(
        p for p in finding.affected_products if p.vendor == "cisco" and "dna_spaces" in (p.product or "")
    )
    assert entry.product == "dna_spaces:_connector"


def test_normalize_nvd_falls_back_to_cve_id_when_no_cisa_name():
    payload = {**_LOG4SHELL_CVE, "cisaVulnerabilityName": None}
    payload.pop("cisaVulnerabilityName")
    finding = normalize_nvd(payload)
    assert finding.title == "CVE-2021-44228"


def test_normalize_nvd_handles_missing_metrics_and_descriptions():
    payload = {"id": "CVE-2099-0001", "descriptions": [], "metrics": {}, "configurations": []}
    finding = normalize_nvd(payload)
    assert finding.severity == "Unknown"
    assert finding.cvss_score is None
    assert finding.description == ""
    assert finding.affected_products == []
    assert finding.published_at is None
    assert finding.updated_at is None
