CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE ingestion_runs (
	run_id UUID NOT NULL,
	source_name VARCHAR NOT NULL,
	source_type VARCHAR NOT NULL,
	source_file VARCHAR NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	status VARCHAR NOT NULL,
	total_records INTEGER NOT NULL,
	accepted_records INTEGER NOT NULL,
	rejected_records INTEGER NOT NULL,
	duplicate_records INTEGER NOT NULL,
	warning_count INTEGER NOT NULL,
	error_count INTEGER NOT NULL,
	summary JSONB NOT NULL,
	PRIMARY KEY (run_id)
);
CREATE INDEX ix_ingestion_runs_started_at ON ingestion_runs (started_at);
CREATE TABLE raw_source_records (
	id UUID NOT NULL,
	run_id UUID NOT NULL,
	position INTEGER NOT NULL,
	kind VARCHAR NOT NULL,
	payload JSONB NOT NULL,
	outcome VARCHAR NOT NULL,
	issues JSONB NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (run_id, position),
	FOREIGN KEY(run_id) REFERENCES ingestion_runs (run_id)
);
CREATE TABLE environmental_observations (
	grid_id VARCHAR NOT NULL,
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
	wind_speed_kmh FLOAT NOT NULL,
	wind_bearing_deg FLOAT NOT NULL,
	terrain_slope_deg FLOAT NOT NULL,
	fuel_dryness_index FLOAT NOT NULL,
	geom geometry(POINT,4326) NOT NULL,
	source VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source, grid_id, timestamp),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX idx_environmental_observations_geom ON environmental_observations USING gist (geom);
CREATE INDEX ix_environmental_observations_raw_id ON environmental_observations (raw_id);
CREATE INDEX ix_environmental_observations_timestamp ON environmental_observations (timestamp);
CREATE INDEX ix_grid_time ON environmental_observations (grid_id, timestamp);
CREATE TABLE natural_events (
	event_id VARCHAR NOT NULL,
	title VARCHAR NOT NULL,
	categories JSONB NOT NULL,
	source VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source, event_id),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX ix_category ON natural_events USING gin (categories);
CREATE INDEX ix_natural_events_event_id ON natural_events (event_id);
CREATE INDEX ix_natural_events_raw_id ON natural_events (raw_id);
CREATE TABLE protected_geofences (
	geom geometry(POLYGON,4326) NOT NULL,
	zone_id VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	category VARCHAR NOT NULL,
	priority VARCHAR NOT NULL,
	source VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source, zone_id),
	CHECK (ST_IsValid(geom)),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX idx_protected_geofences_geom ON protected_geofences USING gist (geom);
CREATE INDEX ix_protected_geofences_raw_id ON protected_geofences (raw_id);
CREATE TABLE thermal_detections (
	detection_id VARCHAR NOT NULL,
	geom geometry(POINT,4326) NOT NULL,
	acq_time TIMESTAMP WITH TIME ZONE NOT NULL,
	frp_mw FLOAT,
	confidence_numeric FLOAT,
	confidence_label VARCHAR,
	satellite VARCHAR,
	daynight VARCHAR,
	source VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source, detection_id),
	CHECK (frp_mw >= 0),
	CHECK (confidence_numeric IS NULL OR confidence_label IS NULL),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX idx_thermal_detections_geom ON thermal_detections USING gist (geom);
CREATE INDEX ix_thermal_detections_acq_time ON thermal_detections (acq_time);
CREATE INDEX ix_thermal_detections_detection_id ON thermal_detections (detection_id);
CREATE INDEX ix_thermal_detections_raw_id ON thermal_detections (raw_id);
CREATE TABLE uav_depots (
	geom geometry(POINT,4326) NOT NULL,
	depot_id VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	uav_model VARCHAR NOT NULL,
	max_battery_min FLOAT NOT NULL,
	cruise_airspeed_kmh FLOAT NOT NULL,
	sensor_swath_m FLOAT NOT NULL,
	max_safe_wind_kmh FLOAT NOT NULL,
	mandatory_rtb_reserve_pct FLOAT NOT NULL,
	source VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (source, depot_id),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX idx_uav_depots_geom ON uav_depots USING gist (geom);
CREATE INDEX ix_uav_depots_raw_id ON uav_depots (raw_id);
CREATE TABLE event_geometries (
	event_fk INTEGER NOT NULL,
	observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
	geom geometry(GEOMETRY,4326) NOT NULL,
	fingerprint VARCHAR NOT NULL,
	id SERIAL NOT NULL,
	raw_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (event_fk, fingerprint),
	CHECK (GeometryType(geom) IN ('POINT','POLYGON') AND ST_IsValid(geom)),
	FOREIGN KEY(event_fk) REFERENCES natural_events (id),
	FOREIGN KEY(raw_id) REFERENCES raw_source_records (id)
);
CREATE INDEX idx_event_geometries_geom ON event_geometries USING gist (geom);
CREATE INDEX ix_event_geometries_observed_at ON event_geometries (observed_at);
CREATE INDEX ix_event_geometries_raw_id ON event_geometries (raw_id);
