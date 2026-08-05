"""Finding-to-asset matcher: three confidence stages, at most one match
result per (finding, asset) pair."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

import psycopg

from src.matching.version_ranges import is_version_in_range
from src.normalizer.models import AffectedProduct, NormalizedFinding

# Default threshold for Stage 3 (fuzzy) matches. word_similarity() scores
# tend to run high for genuine substring matches (see matcher's module
# docstring / study-notes section 20) -- 0.3 is a deliberately conservative
# floor, not a tuned "best" value.
FUZZY_MATCH_THRESHOLD = 0.3

Confidence = Literal["high", "medium", "low"]

_UNESCAPED_COLON_RE = re.compile(r"(?<!\\):")


@dataclass(frozen=True)
class MatchResult:
    asset_id: int
    confidence: Confidence
    match_reason: str
    # None as returned by match_finding() itself, which never persists
    # anything -- the caller (the orchestrator, Task 12.1) fills this in
    # after calling upsert_match_result(), then passes the completed
    # MatchResult on to create_alert_jobs_for_match() (Task 8.1).
    match_result_id: int | None = None


def _cpe_product_identity(cpe: str) -> str:
    """CPE with the version field wildcarded, so a version-pinned CPE and a
    version-wildcarded CPE for the same product compare equal, e.g.
    'cpe:2.3:a:v:p:1.2.3:*:...' and 'cpe:2.3:a:v:p:*:*:...' both normalize
    to the same identity string.

    CPE 2.3 layout: cpe:2.3:part:vendor:product:version:update:edition:
    language:sw_edition:target_sw:target_hw:other -- version is index 5,
    not 4 (index 4 is product).
    """
    parts = _UNESCAPED_COLON_RE.split(cpe)
    if len(parts) < 6:
        return cpe
    parts[5] = "*"
    return ":".join(parts)


def _cpe_version(cpe: str) -> str | None:
    """Extracts the version field (index 5) of a CPE, or None if it's
    wildcarded/absent."""
    parts = _UNESCAPED_COLON_RE.split(cpe)
    if len(parts) < 6:
        return None
    version = parts[5]
    return None if version in ("*", "-", "") else version


def _purl_product_identity(purl: str) -> str:
    """PURL with the '@version' suffix removed, e.g.
    'pkg:generic/nginx@1.25.3' -> 'pkg:generic/nginx'."""
    return purl.split("@", 1)[0]


def _matches_version(asset_version: str, product: AffectedProduct) -> bool:
    """True if asset_version is covered by product's version constraint.

    Prefers the explicit version_range when present; otherwise falls back
    to the CPE's own pinned version component (if any), treated as an
    exact-match range. An affected_product with no version information at
    all (fully wildcarded CPE, no version_range) never matches -- there's
    nothing to check the asset's version against, and matching regardless
    of version would be too permissive for a "structured" match stage.
    """
    if product.version_range is not None:
        return is_version_in_range(asset_version, product.version_range)
    if product.cpe:
        cpe_version = _cpe_version(product.cpe)
        if cpe_version is not None:
            return is_version_in_range(asset_version, cpe_version)
    return False


def _stage1_structured_matches(
    conn: psycopg.Connection, finding: NormalizedFinding
) -> dict[int, str]:
    """High confidence: exact CPE/PURL product match + version range check."""
    if not finding.affected_products:
        return {}

    with conn.cursor() as cur:
        cur.execute(
            "SELECT aa.asset_id, aa.alias_type, aa.alias_value, a.version "
            "FROM asset_aliases aa JOIN assets a ON a.id = aa.asset_id "
            "WHERE aa.alias_type IN ('cpe', 'purl')"
        )
        rows = cur.fetchall()

    matches: dict[int, str] = {}
    for product in finding.affected_products:
        for asset_id, alias_type, alias_value, asset_version in rows:
            if asset_id in matches:
                continue
            if alias_type == "cpe" and product.cpe:
                if _cpe_product_identity(alias_value) != _cpe_product_identity(product.cpe):
                    continue
            elif alias_type == "purl" and product.purl:
                if _purl_product_identity(alias_value) != _purl_product_identity(product.purl):
                    continue
            else:
                continue

            if _matches_version(asset_version, product):
                matches[asset_id] = (
                    f"exact {alias_type} match on {alias_value}, "
                    f"asset version {asset_version} in range"
                )
    return matches


def _stage2_loose_matches(
    conn: psycopg.Connection, finding: NormalizedFinding, exclude: set[int]
) -> dict[int, str]:
    """Medium confidence: case-insensitive vendor/product/name/alias match
    + version range check."""
    if not finding.affected_products:
        return {}

    with conn.cursor() as cur:
        cur.execute("SELECT id, name, vendor, product, version FROM assets")
        assets = cur.fetchall()
        cur.execute(
            "SELECT asset_id, alias_value FROM asset_aliases WHERE alias_type = 'product_name'"
        )
        alias_rows = cur.fetchall()

    aliases_by_asset: dict[int, set[str]] = {}
    for asset_id, alias_value in alias_rows:
        aliases_by_asset.setdefault(asset_id, set()).add(alias_value.lower())

    matches: dict[int, str] = {}
    for product in finding.affected_products:
        candidate_names = {n.lower() for n in (product.vendor, product.product) if n}
        if not candidate_names:
            continue
        for asset_id, name, vendor, asset_product, asset_version in assets:
            if asset_id in exclude or asset_id in matches:
                continue
            asset_names = {v.lower() for v in (name, vendor, asset_product) if v}
            asset_names |= aliases_by_asset.get(asset_id, set())
            if candidate_names & asset_names:
                if _matches_version(asset_version, product):
                    matches[asset_id] = (
                        f"vendor/product/name match, asset version {asset_version} in range"
                    )
    return matches


def _stage3_fuzzy_matches(
    conn: psycopg.Connection,
    finding: NormalizedFinding,
    exclude: set[int],
    threshold: float,
) -> dict[int, str]:
    """Low confidence: trigram word-similarity between the finding's title
    and each asset's name/vendor/product. No version check -- this stage
    is the only one that can ever match Exploit-DB or Full Disclosure
    findings at all, since those sources never populate affected_products
    (see study-notes sections 15 and 20), so it has no structured version
    data to check against in the first place.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id,
                   GREATEST(
                       word_similarity(name, %(title)s),
                       word_similarity(coalesce(vendor, ''), %(title)s),
                       word_similarity(product, %(title)s)
                   ) AS sim
            FROM assets
            WHERE GREATEST(
                       word_similarity(name, %(title)s),
                       word_similarity(coalesce(vendor, ''), %(title)s),
                       word_similarity(product, %(title)s)
                   ) > %(threshold)s
            """,
            {"title": finding.title, "threshold": threshold},
        )
        rows = cur.fetchall()

    return {
        asset_id: f"fuzzy word-similarity {sim:.2f} against finding title"
        for asset_id, sim in rows
        if asset_id not in exclude
    }


def match_finding(
    conn: psycopg.Connection,
    finding: NormalizedFinding,
    fuzzy_threshold: float = FUZZY_MATCH_THRESHOLD,
) -> list[MatchResult]:
    """Matches a normalized finding against seeded assets in three stages,
    each stage only considering assets not already matched by an earlier
    (higher-confidence) stage -- so each asset appears in the result at
    most once, at its single highest-confidence match.
    """
    stage1 = _stage1_structured_matches(conn, finding)
    stage2 = _stage2_loose_matches(conn, finding, exclude=set(stage1))
    stage3 = _stage3_fuzzy_matches(
        conn, finding, exclude=set(stage1) | set(stage2), threshold=fuzzy_threshold
    )

    results = [
        MatchResult(asset_id=asset_id, confidence="high", match_reason=reason)
        for asset_id, reason in stage1.items()
    ]
    results += [
        MatchResult(asset_id=asset_id, confidence="medium", match_reason=reason)
        for asset_id, reason in stage2.items()
    ]
    results += [
        MatchResult(asset_id=asset_id, confidence="low", match_reason=reason)
        for asset_id, reason in stage3.items()
    ]
    return results
