CREATE TABLE IF NOT EXISTS assets (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    vendor TEXT,
    product TEXT NOT NULL,
    version TEXT NOT NULL,
    owner_email TEXT NOT NULL,
    environment TEXT NOT NULL CHECK (environment IN ('dev', 'staging', 'prod')),
    criticality TEXT NOT NULL CHECK (criticality IN ('low', 'medium', 'high', 'critical')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS asset_aliases (
    id BIGSERIAL PRIMARY KEY,
    asset_id BIGINT NOT NULL REFERENCES assets(id) ON DELETE RESTRICT,
    alias_type TEXT NOT NULL CHECK (alias_type IN ('cpe', 'purl', 'product_name')),
    alias_value TEXT NOT NULL,
    UNIQUE (asset_id, alias_type, alias_value)
);

CREATE INDEX IF NOT EXISTS idx_asset_aliases_type_value
    ON asset_aliases (alias_type, alias_value);

CREATE INDEX IF NOT EXISTS idx_asset_aliases_asset_id
    ON asset_aliases (asset_id);