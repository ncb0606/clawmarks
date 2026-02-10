-- Clawmarks Database Schema v1.0
-- SQLite with WAL mode, FTS5 full-text search

PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

-- Schema versioning
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

INSERT INTO schema_version (version, applied_at) VALUES (1, datetime('now'));

-- Main bookmarks table
CREATE TABLE IF NOT EXISTS bookmarks (
    rowid INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid TEXT NOT NULL UNIQUE,
    domain TEXT NOT NULL,
    subdomain TEXT,
    full_url TEXT NOT NULL UNIQUE,
    title TEXT,
    description TEXT,
    category TEXT,
    keywords TEXT,          -- JSON array serialized
    usage_context TEXT,     -- One sentence: why bookmarked
    detailed_notes TEXT CHECK(length(detailed_notes) <= 1500),
    date_added TEXT NOT NULL,
    last_accessed TEXT,
    access_count INTEGER DEFAULT 0,
    added_by TEXT CHECK(added_by IN ('user', 'stella_auto', 'system', 'csv_import')),
    importance_score INTEGER DEFAULT 5 CHECK(importance_score BETWEEN 1 AND 10),
    status TEXT DEFAULT 'active' CHECK(status IN ('active', 'archived', 'suggest_delete')),
    metadata TEXT           -- JSON for future extensibility
);

CREATE INDEX IF NOT EXISTS idx_uuid ON bookmarks(uuid);
CREATE INDEX IF NOT EXISTS idx_domain ON bookmarks(domain);
CREATE INDEX IF NOT EXISTS idx_category ON bookmarks(category);
CREATE INDEX IF NOT EXISTS idx_status ON bookmarks(status);
CREATE INDEX IF NOT EXISTS idx_last_accessed ON bookmarks(last_accessed);
CREATE INDEX IF NOT EXISTS idx_importance ON bookmarks(importance_score);

-- Full-text search virtual table
CREATE VIRTUAL TABLE IF NOT EXISTS bookmarks_fts USING fts5(
    title, description, keywords, usage_context, detailed_notes,
    content=bookmarks,
    content_rowid=rowid
);

-- FTS sync triggers
CREATE TRIGGER IF NOT EXISTS bookmarks_ai AFTER INSERT ON bookmarks BEGIN
    INSERT INTO bookmarks_fts(rowid, title, description, keywords, usage_context, detailed_notes)
    VALUES (new.rowid, new.title, new.description, new.keywords, new.usage_context, new.detailed_notes);
END;

CREATE TRIGGER IF NOT EXISTS bookmarks_ad AFTER DELETE ON bookmarks BEGIN
    INSERT INTO bookmarks_fts(bookmarks_fts, rowid, title, description, keywords, usage_context, detailed_notes)
    VALUES ('delete', old.rowid, old.title, old.description, old.keywords, old.usage_context, old.detailed_notes);
END;

CREATE TRIGGER IF NOT EXISTS bookmarks_au AFTER UPDATE ON bookmarks BEGIN
    INSERT INTO bookmarks_fts(bookmarks_fts, rowid, title, description, keywords, usage_context, detailed_notes)
    VALUES ('delete', old.rowid, old.title, old.description, old.keywords, old.usage_context, old.detailed_notes);
    INSERT INTO bookmarks_fts(rowid, title, description, keywords, usage_context, detailed_notes)
    VALUES (new.rowid, new.title, new.description, new.keywords, new.usage_context, new.detailed_notes);
END;

-- Access history table
CREATE TABLE IF NOT EXISTS access_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    bookmark_uuid TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    action TEXT CHECK(action IN ('accessed', 'added', 'modified', 'searched', 'archived', 'deleted', 'restored', 'imported')),
    context TEXT,
    triggered_by TEXT CHECK(triggered_by IN ('user', 'stella_auto', 'web_ui', 'scheduled_task', 'csv_import')),
    FOREIGN KEY (bookmark_uuid) REFERENCES bookmarks(uuid) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_history_bookmark ON access_history(bookmark_uuid);
CREATE INDEX IF NOT EXISTS idx_history_timestamp ON access_history(timestamp);
CREATE INDEX IF NOT EXISTS idx_history_action ON access_history(action);

-- Blacklist table
CREATE TABLE IF NOT EXISTS blacklist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain TEXT NOT NULL UNIQUE,
    reason TEXT,
    date_added TEXT NOT NULL,
    added_by TEXT CHECK(added_by IN ('system', 'user'))
);

CREATE INDEX IF NOT EXISTS idx_blacklist_domain ON blacklist(domain);
