CREATE TABLE cluster_runs (
	run_id UUID NOT NULL,
	source VARCHAR NOT NULL,
	algorithm VARCHAR NOT NULL,
	parameters JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	summary JSONB NOT NULL,
	PRIMARY KEY (run_id)
);

CREATE INDEX ix_cluster_source_created ON cluster_runs (source, created_at);

CREATE TABLE candidate_clusters (
	run_id UUID NOT NULL,
	cluster_id UUID NOT NULL,
	geom geometry(POINT,4326) NOT NULL,
	bbox JSONB NOT NULL,
	detection_count INTEGER NOT NULL,
	first_at TIMESTAMP WITH TIME ZONE NOT NULL,
	last_at TIMESTAMP WITH TIME ZONE NOT NULL,
	duration_seconds FLOAT NOT NULL,
	frp_count INTEGER NOT NULL,
	mean_frp_mw FLOAT,
	max_frp_mw FLOAT,
	PRIMARY KEY (run_id, cluster_id),
	CHECK (detection_count > 0 AND last_at >= first_at),
	FOREIGN KEY(run_id) REFERENCES cluster_runs (run_id)
);

CREATE INDEX idx_candidate_clusters_geom ON candidate_clusters USING gist (geom);

CREATE TABLE cluster_assignments (
	run_id UUID NOT NULL,
	detection_fk INTEGER NOT NULL,
	cluster_id UUID,
	role VARCHAR NOT NULL,
	reason VARCHAR,
	PRIMARY KEY (run_id, detection_fk),
	FOREIGN KEY(run_id, cluster_id) REFERENCES candidate_clusters (run_id, cluster_id),
	CHECK ((role IN ('core','border') AND cluster_id IS NOT NULL) OR (role IN ('noise','skipped') AND cluster_id IS NULL)),
	FOREIGN KEY(run_id) REFERENCES cluster_runs (run_id),
	FOREIGN KEY(detection_fk) REFERENCES thermal_detections (id)
);

CREATE INDEX ix_assignment_cluster ON cluster_assignments (run_id, cluster_id);
