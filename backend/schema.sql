PRAGMA auto_vacuum=FULL;
PRAGMA foreign_keys=ON;
PRAGMA journal_mode=WAL;
PRAGMA synchronous=FULL;
PRAGMA secure_delete=ON;
PRAGMA busy_timeout=5000;
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS samples (volume TEXT, at REAL, total INTEGER, free INTEGER);
CREATE INDEX IF NOT EXISTS by_time ON samples(volume, at);
CREATE TABLE IF NOT EXISTS events (at REAL, kind TEXT, trace TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, at REAL, volume TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS by_volume ON reports(volume,at);
CREATE TABLE IF NOT EXISTS file_index (volume TEXT, id TEXT, at REAL, path TEXT, size INTEGER, data TEXT, cycle TEXT NOT NULL DEFAULT '', parent TEXT NOT NULL DEFAULT '', extension TEXT NOT NULL DEFAULT '', PRIMARY KEY(volume,id));
CREATE INDEX IF NOT EXISTS by_size ON file_index(volume,size DESC);
CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, at REAL, volume TEXT, status TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS transfer_journal (
    operation TEXT PRIMARY KEY REFERENCES proposals(id) ON DELETE CASCADE,
    phase TEXT NOT NULL, at REAL NOT NULL, partial TEXT, identity TEXT, digest BLOB
);
CREATE INDEX IF NOT EXISTS by_status ON proposals(status,at);
CREATE TABLE IF NOT EXISTS usage (month TEXT PRIMARY KEY, reserved REAL, tokens INTEGER);
CREATE TABLE IF NOT EXISTS folder_samples (volume TEXT, path TEXT, at REAL, size INTEGER, items INTEGER, PRIMARY KEY(volume,path));
CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, at REAL, body TEXT);

CREATE TABLE IF NOT EXISTS searches (
    id TEXT PRIMARY KEY, at REAL NOT NULL, volume TEXT NOT NULL,
    title TEXT NOT NULL, criteria TEXT NOT NULL
);
