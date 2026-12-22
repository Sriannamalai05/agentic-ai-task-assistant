"""Unit tests for the plain Python task functions."""

from pathlib import Path

import pytest

from tools.task_tool import create_task, delete_task, list_tasks, update_task


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "tasks.sqlite3"


def test_create_task_and_filter_by_status(db_path: Path) -> None:
    task = create_task(
        "Read syllabus",
        description="List the exam topics",
        priority="high",
        due_date="2026-11-20",
        db_path=db_path,
    )

    assert task["id"] > 0
    assert task["title"] == "Read syllabus"
    assert task["status"] == "todo"
    assert task["due_date"] == "2026-11-20"
    assert len(list_tasks(status="todo", db_path=db_path)) == 1
    assert list_tasks(status="done", db_path=db_path) == []


def test_update_task_and_clear_due_date(db_path: Path) -> None:
    task = create_task("Prepare notes", due_date="2026-11-20", db_path=db_path)

    updated = update_task(
        task["id"],
        {"status": "done", "due_date": None},
        db_path=db_path,
    )

    assert updated is not None
    assert updated["status"] == "done"
    assert updated["due_date"] is None


def test_update_missing_task_returns_none(db_path: Path) -> None:
    assert update_task(999, {"status": "done"}, db_path=db_path) is None


def test_invalid_task_values_raise_helpful_errors(db_path: Path) -> None:
    with pytest.raises(ValueError, match="due_date"):
        create_task("Bad date", due_date="not-a-date", db_path=db_path)

    with pytest.raises(ValueError, match="priority"):
        create_task("Bad priority", priority="urgent", db_path=db_path)


def test_delete_task_reports_whether_row_existed(db_path: Path) -> None:
    task = create_task("Temporary task", db_path=db_path)

    assert delete_task(task["id"], db_path=db_path) is True
    assert delete_task(task["id"], db_path=db_path) is False
