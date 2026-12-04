CREATE TABLE industrial_heat_sources (
    source_id VARCHAR NOT NULL,
    name VARCHAR NOT NULL,
    source_type VARCHAR NOT NULL,
    country VARCHAR NOT NULL,
    geom geometry(POINT,4326) NOT NULL,
    active_years JSONB NOT NULL,
    annual_data JSONB NOT NULL,
    source_url VARCHAR NOT NULL,
    release VARCHAR NOT NULL,
    attribution VARCHAR NOT NULL,
    source VARCHAR NOT NULL,
    id SERIAL NOT NULL,
    raw_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (source, source_id),
    FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);

CREATE INDEX idx_industrial_heat_sources_geom ON industrial_heat_sources USING gist (geom);
CREATE INDEX ix_industrial_heat_sources_raw_id ON industrial_heat_sources (raw_id);
CREATE INDEX ix_industrial_heat_sources_source_id ON industrial_heat_sources (source_id);
CREATE INDEX ix_industrial_heat_sources_years ON industrial_heat_sources USING gin (active_years);
