-- Core application records. All timestamps are stored as ISO 8601 UTC text.

CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    task_type   TEXT NOT NULL DEFAULT 'study'
                CHECK (task_type IN ('study', 'personal', 'work', 'habit')),
    priority    TEXT NOT NULL DEFAULT 'medium'
                CHECK (priority IN ('low', 'medium', 'high')),
    status      TEXT NOT NULL DEFAULT 'todo'
                CHECK (status IN ('todo', 'done')),
    due_date    TEXT,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time   TEXT NOT NULL,
    task_id    INTEGER,
    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE SET NULL,
    CHECK (start_time < end_time)
);

-- Maps local schedule entries to their Google Calendar event IDs. This lets
-- retries and later syncs avoid creating duplicate Google events.
CREATE TABLE IF NOT EXISTS google_calendar_links (
    local_event_id   INTEGER PRIMARY KEY,
    google_event_id  TEXT NOT NULL UNIQUE,
    synced_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    FOREIGN KEY (local_event_id) REFERENCES events(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    step_no     INTEGER NOT NULL CHECK (step_no > 0),
    actor       TEXT NOT NULL CHECK (actor IN ('USER', 'AGENT', 'TOOL', 'LOG')),
    action      TEXT NOT NULL,
    "input"     TEXT NOT NULL DEFAULT '',
    "output"    TEXT NOT NULL DEFAULT '',
    "timestamp" TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_tasks_status_due_date
    ON tasks(status, due_date);
CREATE INDEX IF NOT EXISTS idx_events_start_time
    ON events(start_time);
CREATE INDEX IF NOT EXISTS idx_logs_session_step
    ON logs(session_id, step_no, id);
