CREATE TABLE IF NOT EXISTS normalized_findings (
    id BIGSERIAL PRIMARY KEY,
    raw_finding_id BIGINT NOT NULL REFERENCES raw_findings(id) ON DELETE RESTRICT,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    severity TEXT CHECK (severity IN ('Critical', 'High', 'Medium', 'Low', 'None', 'Unknown')),
    cvss_score NUMERIC(3,1),
    published_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_normalized_findings_source_extid
    ON normalized_findings (source, external_id);

CREATE TABLE IF NOT EXISTS finding_affected_products (
    id BIGSERIAL PRIMARY KEY,
    finding_id BIGINT NOT NULL REFERENCES normalized_findings(id) ON DELETE RESTRICT,
    vendor TEXT,
    product TEXT,
    cpe TEXT,
    purl TEXT,
    version_range TEXT
);
