"""NVD-specific normalizer: raw CVE JSON -> NormalizedFinding."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from src.normalizer.models import AffectedProduct, NormalizedFinding, Severity

_SEVERITY_MAP: dict[str, Severity] = {
    "CRITICAL": "Critical",
    "HIGH": "High",
    "MEDIUM": "Medium",
    "LOW": "Low",
    "NONE": "None",
}

# Preference order: newest CVSS version first.
_CVSS_METRIC_KEYS = ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2")

_UNESCAPED_COLON_RE = re.compile(r"(?<!\\):")


def _map_severity(raw_severity: str | None) -> Severity:
    if raw_severity is None:
        return "Unknown"
    return _SEVERITY_MAP.get(raw_severity.upper(), "Unknown")


def _parse_nvd_datetime(value: str | None) -> datetime | None:
    """NVD timestamps carry no UTC offset in the JSON but are documented as UTC."""
    if not value:
        return None
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


def _pick_primary_cvss(metrics: dict) -> tuple[str | None, Decimal | None]:
    """Returns (baseSeverity, baseScore) from the highest-priority CVSS version present.

    Prefers v3.1 > v3.0 > v2, and within a version prefers the entry marked
    type="Primary" (NVD's own assessment) over "Secondary" (CNA-supplied).
    v3.x nests baseSeverity inside cvssData; v2 puts it as a sibling of
    cvssData instead -- both locations are checked since the field lives in
    a different place depending on CVSS version.
    """
    for key in _CVSS_METRIC_KEYS:
        entries = metrics.get(key)
        if not entries:
            continue
        entry = next((e for e in entries if e.get("type") == "Primary"), entries[0])
        cvss_data = entry.get("cvssData", {})
        base_score = cvss_data.get("baseScore")
        base_severity = cvss_data.get("baseSeverity") or entry.get("baseSeverity")
        score = Decimal(str(base_score)) if base_score is not None else None
        return base_severity, score
    return None, None


def _cpe_vendor_product(cpe: str) -> tuple[str | None, str | None]:
    """Extract (vendor, product) from a CPE 2.3 formatted string.

    Splits on unescaped colons only, since a field can itself contain a
    literal colon backslash-escaped as '\\:' (e.g. 'dna_spaces\\:_connector')
    -- a naive str.split(':') would wrongly break that into two fields.
    """
    # cpe:2.3:part:vendor:product:version:update:edition:language:sw_edition:target_sw:target_hw:other
    parts = _UNESCAPED_COLON_RE.split(cpe)
    if len(parts) < 5:
        return None, None
    return parts[3].replace("\\", ""), parts[4].replace("\\", "")


def _version_range(cpe_match: dict) -> str | None:
    """Formats a cpeMatch entry's version bounds to match the range syntax
    Task 7.1's is_version_in_range() will parse: '< x', '<= x', '> x',
    '>= x', or a closed 'x - y' range."""
    start_incl = cpe_match.get("versionStartIncluding")
    start_excl = cpe_match.get("versionStartExcluding")
    end_incl = cpe_match.get("versionEndIncluding")
    end_excl = cpe_match.get("versionEndExcluding")

    start = start_incl or start_excl
    end = end_incl or end_excl

    if start and end:
        return f"{start} – {end}"
    if end_excl:
        return f"< {end_excl}"
    if end_incl:
        return f"<= {end_incl}"
    if start_excl:
        return f"> {start_excl}"
    if start_incl:
        return f">= {start_incl}"
    return None


def _affected_products(configurations: list[dict]) -> list[AffectedProduct]:
    """Flattens every vulnerable=true cpeMatch entry across all configuration
    nodes into an AffectedProduct.

    Does not attempt to preserve the AND/OR boolean structure between nodes
    (e.g. a "vulnerable=false" hardware entry paired with a "vulnerable=true"
    firmware entry, meaning "only when running on this hardware") --
    NormalizedFinding.affected_products is a flat list, and Task 7's matcher
    works from CPE/vendor/product/version_range directly, not configuration
    trees. Entries marked vulnerable=false are skipped entirely.
    """
    products: list[AffectedProduct] = []
    for config in configurations:
        for node in config.get("nodes", []):
            for cpe_match in node.get("cpeMatch", []):
                if not cpe_match.get("vulnerable"):
                    continue
                cpe = cpe_match["criteria"]
                vendor, product = _cpe_vendor_product(cpe)
                products.append(
                    AffectedProduct(
                        vendor=vendor,
                        product=product,
                        cpe=cpe,
                        purl=None,
                        version_range=_version_range(cpe_match),
                    )
                )
    return products


def normalize_nvd(raw_payload: dict[str, Any]) -> NormalizedFinding:
    """Converts a raw NVD CVE payload (the 'cve' object from the API response
    -- i.e. raw_findings.raw_payload for source='nvd') into a NormalizedFinding.
    """
    descriptions = raw_payload.get("descriptions", [])
    description = next(
        (d["value"] for d in descriptions if d.get("lang") == "en"),
        descriptions[0]["value"] if descriptions else "",
    )

    base_severity, cvss_score = _pick_primary_cvss(raw_payload.get("metrics", {}))

    return NormalizedFinding(
        source="nvd",
        external_id=raw_payload["id"],
        # NVD has no short-title field; fall back to the CISA KEV name when
        # present (only set for actively-exploited CVEs), else the CVE ID.
        title=raw_payload.get("cisaVulnerabilityName") or raw_payload["id"],
        description=description,
        severity=_map_severity(base_severity),
        cvss_score=cvss_score,
        published_at=_parse_nvd_datetime(raw_payload.get("published")),
        updated_at=_parse_nvd_datetime(raw_payload.get("lastModified")),
        affected_products=_affected_products(raw_payload.get("configurations", [])),
    )
