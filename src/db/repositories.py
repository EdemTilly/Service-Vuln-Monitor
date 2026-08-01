"""Database repository functions: upsert operations for pipeline tables."""

import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

from src.normalizer.models import NormalizedFinding
from src.sources.base import SourceRecord


def _canonical_hash(payload: dict) -> str:
    """SHA-256 hex digest of payload as canonical (sorted-key) JSON."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def upsert_raw_finding(conn: psycopg.Connection, record: SourceRecord) -> int:
    """Insert or update a raw finding, keyed on (source, external_id).

    payload_hash is recomputed here from raw_payload rather than trusted from
    the caller, so the stored hash always matches the stored payload.
    first_seen_at is preserved across repeat calls; last_seen_at advances
    each time. Returns the row id.
    """
    payload_hash = _canonical_hash(record["raw_payload"])
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO raw_findings (source, external_id, raw_payload, payload_hash)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (source, external_id) DO UPDATE SET
                raw_payload = EXCLUDED.raw_payload,
                payload_hash = EXCLUDED.payload_hash,
                last_seen_at = now()
            RETURNING id
            """,
            (
                record["source"],
                record["external_id"],
                Jsonb(record["raw_payload"]),
                payload_hash,
            ),
        )
        row_id = cur.fetchone()[0]
    conn.commit()
    return row_id


def upsert_normalized_finding(
    conn: psycopg.Connection, raw_finding_id: int, finding: NormalizedFinding
) -> int:
    """Insert or update a normalized finding, keyed on (source, external_id).

    All mutable fields are overwritten on conflict; raw_finding_id and the
    (source, external_id) identity are not (the latter is the conflict key
    itself, so it's never touched by DO UPDATE regardless). Returns the row id.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO normalized_findings
                (raw_finding_id, source, external_id, title, description,
                 severity, cvss_score, published_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (source, external_id) DO UPDATE SET
                title = EXCLUDED.title,
                description = EXCLUDED.description,
                severity = EXCLUDED.severity,
                cvss_score = EXCLUDED.cvss_score,
                published_at = EXCLUDED.published_at,
                updated_at = EXCLUDED.updated_at
            RETURNING id
            """,
            (
                raw_finding_id,
                finding.source,
                finding.external_id,
                finding.title,
                finding.description,
                finding.severity,
                finding.cvss_score,
                finding.published_at,
                finding.updated_at,
            ),
        )
        row_id = cur.fetchone()[0]
    conn.commit()
    return row_id


def upsert_match_result(
    conn: psycopg.Connection,
    finding_id: int,
    asset_id: int,
    confidence: str,
    match_reason: str,
) -> int:
    """Insert or update a match result, keyed on (finding_id, asset_id).

    A finding can match the same asset through only one confidence tier at
    a time -- re-running the matcher updates confidence/match_reason on the
    existing row instead of creating a duplicate. Returns the row id.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO match_results (finding_id, asset_id, confidence, match_reason)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (finding_id, asset_id) DO UPDATE SET
                confidence = EXCLUDED.confidence,
                match_reason = EXCLUDED.match_reason
            RETURNING id
            """,
            (finding_id, asset_id, confidence, match_reason),
        )
        row_id = cur.fetchone()[0]
    conn.commit()
    return row_id


def insert_alert_job(
    conn: psycopg.Connection,
    match_result_id: int,
    recipient_email: str,
    subject: str,
    body: str,
) -> int | None:
    """Insert a pending alert job for (match_result_id, recipient_email).

    Uses DO NOTHING rather than DO UPDATE: once a job exists for this pair,
    a later scrape recomputing the same match must not silently reset its
    status/attempts back to pending. Returns the new row id, or None if a
    job for this pair already existed (insert was skipped).
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO alert_jobs (match_result_id, status, recipient_email, subject, body)
            VALUES (%s, 'pending', %s, %s, %s)
            ON CONFLICT (match_result_id, recipient_email) DO NOTHING
            RETURNING id
            """,
            (match_result_id, recipient_email, subject, body),
        )
        row = cur.fetchone()
        row_id = row[0] if row else None
    conn.commit()
    return row_id
