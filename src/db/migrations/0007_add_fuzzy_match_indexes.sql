CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS idx_assets_name_trgm
    ON assets USING gin (name gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_assets_product_trgm
    ON assets USING gin (product gin_trgm_ops);
