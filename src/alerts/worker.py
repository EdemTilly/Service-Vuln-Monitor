"""Alert worker: claims pending alert jobs and delivers them via SMTP,
with exponential backoff retry and a dead-letter status on exhaustion."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import psycopg

from src.alerts.smtp_client import SmtpClient, SmtpDeliveryError
from src.config import AppConfig


@dataclass(frozen=True)
class _ClaimedJob:
    id: int
    recipient_email: str
    subject: str
    body: str
    attempts: int


def _claim_one_job(conn: psycopg.Connection) -> _ClaimedJob | None:
    """Claims and locks the single oldest pending-and-due job, sets its
    claimed_at, and commits -- a short transaction that never spans the
    slow SMTP call, so other workers can claim other due jobs in the
    meantime (SKIP LOCKED only helps concurrency if the lock is held
    briefly).

    The claiming query filters on claimed_at IS NULL, not just
    status = 'pending': the row lock from FOR UPDATE is released the
    moment this transaction commits, well before the SMTP send even
    starts, so status alone doesn't prevent a second worker from
    re-claiming the same row in that window -- claimed_at, once set, is
    what actually excludes it until _record_success/_record_failure
    resolves it (the latter resets claimed_at to NULL on retry).
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, recipient_email, subject, body, attempts
            FROM alert_jobs
            WHERE status = 'pending' AND claimed_at IS NULL AND next_attempt_at <= now()
            ORDER BY next_attempt_at
            FOR UPDATE SKIP LOCKED
            LIMIT 1
            """
        )
        row = cur.fetchone()
        if row is None:
            conn.commit()
            return None

        job_id, recipient_email, subject, body, attempts = row
        cur.execute("UPDATE alert_jobs SET claimed_at = now() WHERE id = %s", (job_id,))
    conn.commit()
    return _ClaimedJob(
        id=job_id, recipient_email=recipient_email, subject=subject, body=body, attempts=attempts
    )


def _record_success(conn: psycopg.Connection, job: _ClaimedJob) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO alert_attempts (alert_job_id, status) VALUES (%s, 'success')",
            (job.id,),
        )
        cur.execute(
            "UPDATE alert_jobs SET status = 'sent', sent_at = now() WHERE id = %s",
            (job.id,),
        )
    conn.commit()


def _record_failure(
    conn: psycopg.Connection, config: AppConfig, job: _ClaimedJob, error_message: str
) -> None:
    new_attempts = job.attempts + 1
    # Exponential backoff on the post-increment attempt count, capped at
    # 240 minutes: attempt 1 -> 10min, attempt 2 -> 20min, attempt 3 ->
    # 40min, ... never exceeding the cap.
    backoff_minutes = min(5 * (2**new_attempts), 240)

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO alert_attempts (alert_job_id, status, error_message) VALUES (%s, 'failure', %s)",
            (job.id, error_message),
        )
        if new_attempts >= config.alert_max_attempts:
            cur.execute(
                "UPDATE alert_jobs SET status = 'dead', attempts = %s, last_error = %s WHERE id = %s",
                (new_attempts, error_message, job.id),
            )
        else:
            # claimed_at must be reset to NULL: with claim_and_send's
            # "claimed_at IS NULL" claiming filter, a retried job left with
            # a stale claimed_at from this attempt would never be
            # re-claimable, even once its next_attempt_at arrives.
            cur.execute(
                "UPDATE alert_jobs SET attempts = %s, last_error = %s, "
                "next_attempt_at = now() + %s, claimed_at = NULL WHERE id = %s",
                (new_attempts, error_message, timedelta(minutes=backoff_minutes), job.id),
            )
    conn.commit()


def claim_and_send(conn: psycopg.Connection, smtp_client: SmtpClient, config: AppConfig) -> int:
    """Claims and attempts delivery of every currently pending-and-due
    alert job, one at a time, until none remain. Returns the count
    processed (successes and failures both count).
    """
    processed = 0
    while True:
        job = _claim_one_job(conn)
        if job is None:
            break

        try:
            smtp_client.send_email(job.recipient_email, job.subject, job.body)
        except SmtpDeliveryError as exc:
            _record_failure(conn, config, job, str(exc))
        else:
            _record_success(conn, job)

        processed += 1

    return processed
