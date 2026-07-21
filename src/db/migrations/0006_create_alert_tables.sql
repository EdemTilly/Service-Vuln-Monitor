CREATE TABLE IF NOT EXISTS alert_jobs (
    id BIGSERIAL PRIMARY KEY,
    match_result_id BIGINT NOT NULL REFERENCES match_results(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'sent', 'dead')),
    recipient_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    claimed_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    last_error TEXT,
    UNIQUE (match_result_id, recipient_email)
);

CREATE INDEX IF NOT EXISTS idx_alert_jobs_pending
    ON alert_jobs (status, next_attempt_at)
    WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS alert_attempts (
    id BIGSERIAL PRIMARY KEY,
    alert_job_id BIGINT NOT NULL REFERENCES alert_jobs(id) ON DELETE RESTRICT,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL CHECK (status IN ('success', 'failure')),
    smtp_response TEXT,
    error_message TEXT
);
