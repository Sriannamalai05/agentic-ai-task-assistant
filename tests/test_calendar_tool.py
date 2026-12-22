"""Unit tests for the plain Python calendar functions."""

from pathlib import Path

import pytest

from tools.calendar_tool import create_event, delete_event, list_events
from tools.task_tool import create_task, delete_task


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "calendar.sqlite3"


def test_create_event_normalizes_timezone_and_links_task(db_path: Path) -> None:
    task = create_task("Study chapter 1", db_path=db_path)
    event = create_event(
        "Study session",
        "2026-11-20T10:00:00+05:30",
        "2026-11-20T11:00:00+05:30",
        task_id=task["id"],
        db_path=db_path,
    )

    assert event["task_id"] == task["id"]
    assert event["start_time"] == "2026-11-20T04:30:00Z"
    assert event["end_time"] == "2026-11-20T05:30:00Z"
    assert list_events(db_path)[0]["title"] == "Study session"


def test_event_requires_end_after_start(db_path: Path) -> None:
    with pytest.raises(ValueError, match="later than start_time"):
        create_event(
            "Invalid session",
            "2026-11-20T11:00:00Z",
            "2026-11-20T10:00:00Z",
            db_path=db_path,
        )


def test_event_rejects_unknown_task_id(db_path: Path) -> None:
    with pytest.raises(ValueError, match="existing task"):
        create_event(
            "Orphan session",
            "2026-11-20T10:00:00Z",
            "2026-11-20T11:00:00Z",
            task_id=999,
            db_path=db_path,
        )


def test_deleting_task_unlinks_event_and_event_can_be_deleted(db_path: Path) -> None:
    task = create_task("Study chapter 2", db_path=db_path)
    event = create_event(
        "Study session",
        "2026-11-20T10:00:00Z",
        "2026-11-20T11:00:00Z",
        task_id=task["id"],
        db_path=db_path,
    )

    assert delete_task(task["id"], db_path=db_path) is True
    assert list_events(db_path)[0]["task_id"] is None
    assert delete_event(event["id"], db_path=db_path) is True
    assert delete_event(event["id"], db_path=db_path) is False
