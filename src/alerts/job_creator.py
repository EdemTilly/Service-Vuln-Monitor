"""Alert job creation: turns a persisted match result into a pending
alert job, gated by confidence and a valid recipient email."""

from __future__ import annotations

from dataclasses import dataclass

import psycopg

from src.db.repositories import insert_alert_job
from src.matching.matcher import MatchResult
from src.normalizer.models import NormalizedFinding


@dataclass(frozen=True)
class Asset:
    """The subset of an assets row create_alert_jobs_for_match needs."""

    id: int
    name: str
    version: str
    owner_email: str | None


def create_alert_jobs_for_match(
    conn: psycopg.Connection, match: MatchResult, asset: Asset, finding: NormalizedFinding
) -> int | None:
    """Creates a pending alert job for a high/medium confidence match with a
    valid owner_email; returns the new alert_jobs row id.

    Returns None (no job created) when: confidence is 'low', owner_email is
    missing/empty/whitespace-only, or a job for this
    (match_result_id, recipient_email) pair already exists -- the low-level
    ON CONFLICT DO NOTHING in insert_alert_job() handles that last case, so
    both "gated out" and "already exists" collapse to the same None return.
    """
    if match.confidence == "low":
        return None
    if not asset.owner_email or not asset.owner_email.strip():
        return None
    if match.match_result_id is None:
        raise ValueError("match.match_result_id must be set before creating an alert job")

    cvss_str = str(finding.cvss_score) if finding.cvss_score is not None else "N/A"

    subject = (
        f"[{match.confidence.upper()}] {finding.title} affects {asset.name} {asset.version}"
    )
    body = (
        f"Asset: {asset.name} (version {asset.version})\n"
        f"Finding: {finding.title}\n"
        f"Source: {finding.source}\n"
        f"CVSS Score: {cvss_str}\n"
        f"Confidence: {match.confidence}\n"
        f"Match reason: {match.match_reason}\n"
    )

    return insert_alert_job(conn, match.match_result_id, asset.owner_email, subject, body)
