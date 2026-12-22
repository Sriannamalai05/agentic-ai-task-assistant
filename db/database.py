"""SQLite setup and typed helpers for tasks, calendar events, and logs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "assistant.db"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")

TaskRecord = dict[str, Any]
EventRecord = dict[str, Any]
LogRecord = dict[str, Any]

TASK_PRIORITIES = {"low", "medium", "high"}
TASK_STATUSES = {"todo", "done"}
TASK_TYPES = {"study", "personal", "work", "habit"}
LOG_ACTORS = {"USER", "AGENT", "TOOL", "LOG"}
TASK_UPDATE_FIELDS = {
    "title",
    "description",
    "task_type",
    "priority",
    "status",
    "due_date",
}


def _resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the database location and create its parent directory."""

    path = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with row dictionaries and foreign keys enabled."""

    connection = sqlite3.connect(_resolve_db_path(db_path), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database(db_path: str | Path | None = None) -> Path:
    """Create the database file and tables if they do not already exist."""

    path = _resolve_db_path(db_path)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    connection = get_connection(path)
    try:
        connection.executescript(schema)
        task_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(tasks)")
        }
        if "task_type" not in task_columns:
            connection.execute(
                """ALTER TABLE tasks ADD COLUMN task_type TEXT NOT NULL DEFAULT 'study'
                   CHECK (task_type IN ('study', 'personal', 'work', 'habit'))"""
            )
        connection.commit()
    finally:
        connection.close()
    return path


@contextmanager
def _managed_connection(
    db_path: str | Path | None = None,
) -> Iterator[sqlite3.Connection]:
    """Initialize the schema, then commit or roll back and close the connection."""

    initialize_database(db_path)
    with closing(get_connection(db_path)) as connection:
        with connection:
            yield connection


def _row_as_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _validated_date(value: str | None) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValueError("due_date must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("due_date must use YYYY-MM-DD format.") from exc
    if parsed.isoformat() != value:
        raise ValueError("due_date must use YYYY-MM-DD format.")
    return parsed.isoformat()


def _validated_datetime(
    value: str | datetime,
    field_name: str,
) -> tuple[datetime, str]:
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
            value.strip().replace("Z", "+00:00")
        )
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a valid ISO 8601 datetime.") from exc
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    utc_value = parsed.astimezone(timezone.utc).replace(microsecond=0)
    stored_value = utc_value.isoformat(timespec="seconds").replace("+00:00", "Z")
    return utc_value, stored_value


def _validate_task_fields(
    title: Any = None,
    priority: Any = None,
    status: Any = None,
    due_date: Any = None,
    task_type: Any = None,
) -> str | None:
    if title is not None and (not isinstance(title, str) or not title.strip()):
        raise ValueError("Task title must be non-empty text.")
    if priority is not None and (
        not isinstance(priority, str) or priority not in TASK_PRIORITIES
    ):
        raise ValueError("priority must be 'low', 'medium', or 'high'.")
    if status is not None and (
        not isinstance(status, str) or status not in TASK_STATUSES
    ):
        raise ValueError("status must be 'todo' or 'done'.")
    if task_type is not None and (
        not isinstance(task_type, str) or task_type not in TASK_TYPES
    ):
        raise ValueError("task_type must be 'study', 'personal', 'work', or 'habit'.")
    return _validated_date(due_date)


def create_task(
    title: str,
    description: str = "",
    priority: str = "medium",
    status: str = "todo",
    due_date: str | None = None,
    db_path: str | Path | None = None,
    task_type: str = "study",
) -> TaskRecord:
    """Insert a task and return its row as a dictionary."""

    if not isinstance(title, str):
        raise ValueError("Task title must be non-empty text.")
    validated_due_date = _validate_task_fields(
        title,
        priority,
        status,
        due_date,
        task_type=task_type,
    )
    if not isinstance(description, str):
        raise ValueError("Task description must be text.")
    with _managed_connection(db_path) as connection:
        cursor = connection.execute(
            """INSERT INTO tasks
               (title, description, task_type, priority, status, due_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                title.strip(),
                description.strip(),
                task_type,
                priority,
                status,
                validated_due_date,
            ),
        )
        row = connection.execute(
            "SELECT * FROM tasks WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        result = _row_as_dict(row)
    assert result is not None
    return result


def get_task(task_id: int, db_path: str | Path | None = None) -> TaskRecord | None:
    """Fetch one task by ID, or return None when it does not exist."""

    with _managed_connection(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        return _row_as_dict(row)


def list_tasks(
    status: str | None = None,
    db_path: str | Path | None = None,
    task_type: str | None = None,
) -> list[TaskRecord]:
    """List tasks, optionally filtering by status and task type."""

    if status is not None and status not in TASK_STATUSES:
        raise ValueError("status must be 'todo' or 'done'.")
    if task_type is not None and task_type not in TASK_TYPES:
        raise ValueError("task_type must be 'study', 'personal', 'work', or 'habit'.")
    query = "SELECT * FROM tasks"
    filters: list[str] = []
    parameters: list[str] = []
    if status is not None:
        filters.append("status = ?")
        parameters.append(status)
    if task_type is not None:
        filters.append("task_type = ?")
        parameters.append(task_type)
    if filters:
        query += " WHERE " + " AND ".join(filters)
    query += " ORDER BY due_date IS NULL, due_date, id"
    with _managed_connection(db_path) as connection:
        rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]


def update_task(
    task_id: int,
    updates: Mapping[str, Any],
    db_path: str | Path | None = None,
) -> TaskRecord | None:
    """Update allowed task fields; return None if the task ID was not found."""

    if not updates:
        raise ValueError("Provide at least one task field to update.")
    unknown_fields = set(updates) - TASK_UPDATE_FIELDS
    if unknown_fields:
        names = ", ".join(sorted(unknown_fields))
        raise ValueError(f"Unsupported task field(s): {names}.")

    values = dict(updates)
    if "title" in values and (
        not isinstance(values["title"], str) or not values["title"].strip()
    ):
        raise ValueError("Task title must be non-empty text.")
    if "priority" in values and (
        not isinstance(values["priority"], str)
        or values["priority"] not in TASK_PRIORITIES
    ):
        raise ValueError("priority must be 'low', 'medium', or 'high'.")
    if "status" in values and (
        not isinstance(values["status"], str)
        or values["status"] not in TASK_STATUSES
    ):
        raise ValueError("status must be 'todo' or 'done'.")
    _validate_task_fields(
        title=values.get("title"),
        priority=values.get("priority"),
        status=values.get("status"),
        due_date=values.get("due_date"),
        task_type=values.get("task_type"),
    )
    if "title" in values:
        values["title"] = values["title"].strip()
    if "description" in values:
        if not isinstance(values["description"], str):
            raise ValueError("Task description must be text.")
        values["description"] = values["description"].strip()
    if "due_date" in values:
        values["due_date"] = _validated_date(values["due_date"])

    assignments = ", ".join(f"{field} = ?" for field in values)
    parameters = tuple(values.values()) + (task_id,)
    with _managed_connection(db_path) as connection:
        cursor = connection.execute(
            f"UPDATE tasks SET {assignments} WHERE id = ?", parameters
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        return _row_as_dict(row)


def delete_task(task_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a task; linked events remain with task_id set to NULL."""

    with _managed_connection(db_path) as connection:
        cursor = connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return cursor.rowcount > 0


def create_event(
    title: str,
    start_time: str | datetime,
    end_time: str | datetime,
    task_id: int | None = None,
    db_path: str | Path | None = None,
) -> EventRecord:
    """Create an event; timezone-free datetimes use the computer's local timezone."""

    if not isinstance(title, str) or not title.strip():
        raise ValueError("Event title cannot be empty.")
    start_dt, stored_start = _validated_datetime(start_time, "start_time")
    end_dt, stored_end = _validated_datetime(end_time, "end_time")
    if end_dt <= start_dt:
        raise ValueError("end_time must be later than start_time.")
    try:
        with _managed_connection(db_path) as connection:
            cursor = connection.execute(
                """INSERT INTO events (title, start_time, end_time, task_id)
                   VALUES (?, ?, ?, ?)""",
                (title.strip(), stored_start, stored_end, task_id),
            )
            row = connection.execute(
                "SELECT * FROM events WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            result = _row_as_dict(row)
    except sqlite3.IntegrityError as exc:
        raise ValueError("task_id must refer to an existing task.") from exc
    assert result is not None
    return result


def get_event(event_id: int, db_path: str | Path | None = None) -> EventRecord | None:
    """Fetch one event by ID, or return None when it does not exist."""

    with _managed_connection(db_path) as connection:
        row = connection.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        return _row_as_dict(row)


def list_events(db_path: str | Path | None = None) -> list[EventRecord]:
    """List calendar events ordered by their UTC start time."""

    with _managed_connection(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM events ORDER BY start_time, id"
        ).fetchall()
        return [dict(row) for row in rows]


def delete_event(event_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a calendar event and report whether a row was removed."""

    with _managed_connection(db_path) as connection:
        cursor = connection.execute("DELETE FROM events WHERE id = ?", (event_id,))
        return cursor.rowcount > 0


def get_google_calendar_link(
    local_event_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return the Google event ID linked to a local event, if it was synced."""

    with _managed_connection(db_path) as connection:
        row = connection.execute(
            """SELECT local_event_id, google_event_id, synced_at
               FROM google_calendar_links WHERE local_event_id = ?""",
            (local_event_id,),
        ).fetchone()
        return _row_as_dict(row)


def record_google_calendar_link(
    local_event_id: int,
    google_event_id: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Save or refresh the Google Calendar ID for a local event."""

    if not isinstance(local_event_id, int) or local_event_id < 1:
        raise ValueError("local_event_id must be a positive integer.")
    if not isinstance(google_event_id, str) or not google_event_id.strip():
        raise ValueError("google_event_id cannot be empty.")

    with _managed_connection(db_path) as connection:
        connection.execute(
            """INSERT INTO google_calendar_links
                   (local_event_id, google_event_id)
               VALUES (?, ?)
               ON CONFLICT(local_event_id) DO UPDATE SET
                   google_event_id = excluded.google_event_id,
                   synced_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')""",
            (local_event_id, google_event_id.strip()),
        )
        row = connection.execute(
            """SELECT local_event_id, google_event_id, synced_at
               FROM google_calendar_links WHERE local_event_id = ?""",
            (local_event_id,),
        ).fetchone()
        result = _row_as_dict(row)
    assert result is not None
    return result


def list_events_without_google_link(
    db_path: str | Path | None = None,
) -> list[EventRecord]:
    """Return local events that have not yet been copied to Google Calendar."""

    with _managed_connection(db_path) as connection:
        rows = connection.execute(
            """SELECT events.* FROM events
               LEFT JOIN google_calendar_links
                 ON google_calendar_links.local_event_id = events.id
               WHERE google_calendar_links.local_event_id IS NULL
               ORDER BY events.start_time, events.id"""
        ).fetchall()
        return [dict(row) for row in rows]


def _serialize_log_value(value: object) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def add_log(
    session_id: str,
    step_no: int,
    actor: str,
    action: str,
    input_value: object = "",
    output_value: object = "",
    db_path: str | Path | None = None,
) -> LogRecord:
    """Insert one execution-log row and return it as a dictionary."""

    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("session_id cannot be empty.")
    if not isinstance(step_no, int) or isinstance(step_no, bool) or step_no < 1:
        raise ValueError("step_no must be a positive integer.")
    if not isinstance(actor, str) or not isinstance(action, str):
        raise ValueError("actor and action must be text.")
    actor_value = actor.strip().upper()
    if actor_value not in LOG_ACTORS:
        raise ValueError("actor must be USER, AGENT, TOOL, or LOG.")
    if not action.strip():
        raise ValueError("action cannot be empty.")

    with _managed_connection(db_path) as connection:
        cursor = connection.execute(
            """INSERT INTO logs
               (session_id, step_no, actor, action, "input", "output")
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                session_id.strip(), step_no, actor_value, action.strip(),
                _serialize_log_value(input_value),
                _serialize_log_value(output_value),
            ),
        )
        row = connection.execute(
            "SELECT * FROM logs WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
        result = _row_as_dict(row)
    assert result is not None
    return result


def list_logs(
    session_id: str,
    db_path: str | Path | None = None,
) -> list[LogRecord]:
    """List execution-log rows for a session in step order."""

    with _managed_connection(db_path) as connection:
        rows = connection.execute(
            """SELECT * FROM logs WHERE session_id = ?
               ORDER BY step_no, id""",
            (session_id,),
        ).fetchall()
        return [dict(row) for row in rows]
