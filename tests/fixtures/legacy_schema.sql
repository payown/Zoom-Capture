CREATE TABLE IF NOT EXISTS recordings (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL,
    meeting_id TEXT,
    meeting_topic TEXT,
    meeting_type INTEGER,
    host_email TEXT,
    recording_start TEXT,
    recording_end TEXT,
    duration_minutes INTEGER,
    file_type TEXT,
    file_size INTEGER,
    file_path TEXT,
    download_time TEXT,
    zoom_total_size INTEGER,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS meeting_participants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    meeting_id TEXT NOT NULL,
    participant_name TEXT,
    participant_email TEXT,
    join_time TEXT,
    leave_time TEXT,
    duration_seconds INTEGER
);

CREATE TABLE IF NOT EXISTS daily_stats (
    stat_date TEXT PRIMARY KEY,
    total_meetings INTEGER DEFAULT 0,
    total_recordings INTEGER DEFAULT 0,
    total_duration_minutes INTEGER DEFAULT 0,
    total_file_size INTEGER DEFAULT 0,
    total_downloaded INTEGER DEFAULT 0,
    computed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_recordings_account ON recordings(account_id);
CREATE INDEX IF NOT EXISTS idx_recordings_start ON recordings(recording_start);
CREATE INDEX IF NOT EXISTS idx_recordings_downloaded ON recordings(download_time);
CREATE INDEX IF NOT EXISTS idx_participants_meeting ON meeting_participants(meeting_id);
