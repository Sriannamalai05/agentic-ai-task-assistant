"""Plain Python functions for creating and managing persisted tasks."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Mapping

from db.database import (
    TaskRecord,
    create_task as _create_task,
    delete_task as _delete_task,
    get_task as _get_task,
    list_tasks as _list_tasks,
    update_task as _update_task,
)


def create_task(
    title: str,
    description: str = "",
    priority: str = "medium",
    due_date: str | None = None,
    db_path: str | Path | None = None,
    task_type: Literal["study", "personal", "work", "habit"] = "study",
) -> TaskRecord:
    """Create a typed task with an optional priority and YYYY-MM-DD due date."""

    return _create_task(
        title=title,
        description=description,
        priority=priority,
        due_date=due_date,
        db_path=db_path,
        task_type=task_type,
    )


def get_task(task_id: int, db_path: str | Path | None = None) -> TaskRecord | None:
    """Return one saved task, or None when the task ID does not exist."""

    return _get_task(task_id=task_id, db_path=db_path)


def list_tasks(
    status: str | None = None,
    db_path: str | Path | None = None,
    task_type: str | None = None,
) -> list[TaskRecord]:
    """List saved tasks, optionally filtering by status and type."""

    return _list_tasks(status=status, db_path=db_path, task_type=task_type)


def update_task(
    task_id: int,
    updates: Mapping[str, Any],
    db_path: str | Path | None = None,
) -> TaskRecord | None:
    """Update supplied task fields; pass due_date=None to clear its due date."""

    return _update_task(task_id=task_id, updates=updates, db_path=db_path)


def delete_task(task_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a task and return True if it existed."""

    return _delete_task(task_id=task_id, db_path=db_path)
