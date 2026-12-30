-- Optional PostgreSQL persistence. Apply to the application database before enabling.
CREATE TABLE IF NOT EXISTS ai_fix_jobs (
    id text PRIMARY KEY, owner_id text NOT NULL, scope text NOT NULL,
    stage text NOT NULL, updated double precision NOT NULL, payload text NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ai_fix_active ON ai_fix_jobs(owner_id,scope)
    WHERE stage NOT IN ('done','failed','cancelled');
CREATE INDEX IF NOT EXISTS ai_fix_expiry ON ai_fix_jobs(updated);
