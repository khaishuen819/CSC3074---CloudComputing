-- SQLite for local development only. Use schema.sql for RDS MySQL.
BEGIN;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(username) <= 64),
    password_hash TEXT NOT NULL CHECK (length(password_hash) <= 255),
    is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1))
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    item_type TEXT NOT NULL CHECK (item_type IN ('lost', 'found')),
    title TEXT NOT NULL CHECK (length(trim(title)) > 0 AND length(title) <= 150),
    description TEXT NOT NULL,
    location TEXT NOT NULL CHECK (length(trim(location)) > 0 AND length(location) <= 150),
    photo_key TEXT NOT NULL UNIQUE CHECK (photo_key GLOB 'items/?*' AND length(photo_key) <= 255),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    claimed_by INTEGER REFERENCES users (id)
);

COMMIT;
