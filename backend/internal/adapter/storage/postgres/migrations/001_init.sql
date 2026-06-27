CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS clip_jobs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    youtube_url TEXT NOT NULL,
    max_clips INTEGER NOT NULL,
    skip_render BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    run_dir TEXT NOT NULL DEFAULT '',
    manifest JSONB,
    progress_percent INTEGER NOT NULL DEFAULT 0,
    progress_stage TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_clip_jobs_user_created_at
    ON clip_jobs (user_id, created_at DESC);

ALTER TABLE clip_jobs
    ADD COLUMN IF NOT EXISTS progress_percent INTEGER NOT NULL DEFAULT 0;

ALTER TABLE clip_jobs
    ADD COLUMN IF NOT EXISTS progress_stage TEXT NOT NULL DEFAULT '';
