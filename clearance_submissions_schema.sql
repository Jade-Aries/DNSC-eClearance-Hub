CREATE TABLE IF NOT EXISTS clearance_submissions (
    student_id TEXT PRIMARY KEY,
    submitted_on TEXT NOT NULL,
    deadline_on TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
