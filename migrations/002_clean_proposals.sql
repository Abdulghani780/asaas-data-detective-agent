CREATE TABLE clean_proposals (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    id TEXT NOT NULL UNIQUE,
    dataset_revision TEXT NOT NULL,
    expires_at REAL NOT NULL,
    applied_revision TEXT,
    result_json TEXT
);
