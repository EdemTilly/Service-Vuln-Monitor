CREATE INDEX IF NOT EXISTS idx_normalized_findings_desc_fts
    ON normalized_findings USING gin (to_tsvector('english', description));
