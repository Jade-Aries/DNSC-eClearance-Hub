CREATE TABLE IF NOT EXISTS clearance_verifications (
    id INTEGER PRIMARY KEY,
    clearance_record_id INTEGER NOT NULL UNIQUE
        REFERENCES clearance_records(id) ON DELETE CASCADE,
    verification_token TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_clearance_verifications_token
    ON clearance_verifications (verification_token);
