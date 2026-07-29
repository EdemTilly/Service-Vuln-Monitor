"""Database repository functions: upsert operations for pipeline tables."""

import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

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
