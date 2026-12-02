CREATE TABLE IF NOT EXISTS draft_review_state (
 reviewer TEXT NOT NULL, path TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
 digest TEXT NOT NULL, value TEXT NOT NULL, updated_at TEXT NOT NULL, write_id TEXT NOT NULL,
 PRIMARY KEY(reviewer,path)
);
CREATE TABLE IF NOT EXISTS draft_review_events (
 id TEXT PRIMARY KEY, reviewer TEXT NOT NULL, path TEXT NOT NULL, digest TEXT NOT NULL,
 revision INTEGER NOT NULL, value TEXT NOT NULL, saved_at TEXT NOT NULL
);
