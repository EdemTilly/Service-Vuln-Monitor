"""Shared Hypothesis strategies for generating raw source records across
all three sources (NVD, Exploit-DB, Full Disclosure), used by the
normalizer property tests (Properties 3, 4, 5)."""

from hypothesis import strategies as st

_SAFE_TEXT = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N"), max_codepoint=0x2000),
    min_size=1,
    max_size=15,
)


def _nvd_raw_payloads():
    cve_id = st.builds(lambda n: f"CVE-2024-{n:04d}", st.integers(min_value=1, max_value=9999))
    severity = st.sampled_from(["CRITICAL", "HIGH", "MEDIUM", "LOW", "NONE", None])
    vendor_product = st.tuples(_SAFE_TEXT, _SAFE_TEXT)

    def build(cve_id, description, sev, vendor_product, include_cpe):
        vendor, product = vendor_product
        cpe = f"cpe:2.3:a:{vendor}:{product}:*:*:*:*:*:*:*:*"
        metrics = {}
        if sev is not None:
            metrics["cvssMetricV31"] = [
                {"type": "Primary", "cvssData": {"baseScore": 5.0, "baseSeverity": sev}}
            ]
        configurations = []
        if include_cpe:
            configurations = [
                {"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": cpe}]}]}
            ]
        return {
            "id": cve_id,
            "descriptions": [{"lang": "en", "value": description}],
            "metrics": metrics,
            "configurations": configurations,
        }

    return st.builds(build, cve_id, _SAFE_TEXT, severity, vendor_product, st.booleans())


def _exploitdb_raw_payloads():
    edb_id = st.builds(str, st.integers(min_value=1, max_value=999999))

    def build(edb_id, description, platform, exploit_type):
        return {
            "id": edb_id,
            "description": description,
            "date_published": "2020-01-01",
            "author": "tester",
            "type": exploit_type,
            "platform": platform,
            "date_updated": "2020-01-02",
            "codes": "",
        }

    return st.builds(build, edb_id, _SAFE_TEXT, _SAFE_TEXT, _SAFE_TEXT)


def _full_disclosure_raw_payloads():
    year = st.integers(min_value=2010, max_value=2026)
    month = st.sampled_from(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    msg_id = st.integers(min_value=0, max_value=999)

    def build(year, month, msg_id, subject):
        url = f"https://seclists.org/fulldisclosure/{year}/{month}/{msg_id}"
        return {
            "url": url,
            "subject": subject,
            "author_date": f"Someone ({month} 02)",
            "html": f"<html><body><pre>{subject} body text</pre></body></html>",
        }

    return st.builds(build, year, month, msg_id, _SAFE_TEXT)


def _as_record(source):
    def wrap(raw_payload):
        external_id = raw_payload.get("id") or raw_payload.get("url")
        return {
            "source": source,
            "external_id": external_id,
            "raw_payload": raw_payload,
            "payload_hash": "",
        }

    return wrap


def raw_findings_from_any_source():
    """Generates a SourceRecord-shaped dict from a randomly chosen source,
    with a raw_payload valid enough for that source's normalizer to
    process without raising."""
    return st.one_of(
        _nvd_raw_payloads().map(_as_record("nvd")),
        _exploitdb_raw_payloads().map(_as_record("exploitdb")),
        _full_disclosure_raw_payloads().map(_as_record("full_disclosure")),
    )


def valid_raw_findings():
    """Alias for raw_findings_from_any_source() -- every generated record is
    already guaranteed normalizable, so "valid" and "any source" coincide
    here; kept as a separate name to match tasks.md's own terminology."""
    return raw_findings_from_any_source()
