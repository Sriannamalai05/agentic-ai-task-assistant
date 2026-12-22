"""Offline tests for local-to-Google Calendar synchronization."""

from pathlib import Path
from typing import Any

from db.database import (
    create_event as create_db_event,
    get_google_calendar_link,
)
from integrations import google_calendar
from tools import calendar_tool


class FakeRequest:
    """Small fake for Google API request objects."""

    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response

    def execute(self) -> dict[str, Any]:
        return self.response


class FakeEventsResource:
    """Record API calls without contacting Google."""

    def __init__(self) -> None:
        self.insert_calls: list[dict[str, Any]] = []
        self.list_calls: list[dict[str, Any]] = []
        self.patch_calls: list[dict[str, Any]] = []
        self.search_results: list[dict[str, Any]] = []

    def list(self, **kwargs: Any) -> FakeRequest:
        self.list_calls.append(kwargs)
        return FakeRequest({"items": self.search_results})

    def insert(self, **kwargs: Any) -> FakeRequest:
        self.insert_calls.append(kwargs)
        return FakeRequest(
            {
                "id": f"google-event-{len(self.insert_calls)}",
                "htmlLink": "https://calendar.google.com/event",
            }
        )

    def patch(self, **kwargs: Any) -> FakeRequest:
        self.patch_calls.append(kwargs)
        return FakeRequest({"id": kwargs["eventId"]})


class FakeGoogleService:
    def __init__(self) -> None:
        self.event_resource = FakeEventsResource()

    def events(self) -> FakeEventsResource:
        return self.event_resource


def _make_event(db_path: Path, title: str = "Study session") -> dict[str, Any]:
    return create_db_event(
        title,
        "2026-11-23T18:00:00+05:30",
        "2026-11-23T19:00:00+05:30",
        db_path=db_path,
    )


def test_sync_event_creates_google_event_and_is_idempotent(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    db_path = tmp_path / "calendar.sqlite3"
    event = _make_event(db_path)
    service = FakeGoogleService()
    monkeypatch.setattr(google_calendar, "_get_google_service", lambda: service)

    first_result = google_calendar.sync_event_to_google(event, db_path=db_path)
    second_result = google_calendar.sync_event_to_google(event, db_path=db_path)

    assert first_result["status"] == "synced"
    assert second_result["status"] == "already_synced"
    assert len(service.event_resource.insert_calls) == 1
    body = service.event_resource.insert_calls[0]["body"]
    assert body["summary"] == "Study session"
    assert body["start"]["dateTime"] == "2026-11-23T12:30:00Z"
    assert body["end"]["dateTime"] == "2026-11-23T13:30:00Z"
    assert body["reminders"] == {
        "useDefault": False,
        "overrides": [{"method": "popup", "minutes": 10}],
    }
    assert service.event_resource.patch_calls[0]["body"]["reminders"] == body[
        "reminders"
    ]
    assert get_google_calendar_link(event["id"], db_path=db_path)[
        "google_event_id"
    ] == "google-event-1"


def test_sync_recovers_a_remote_event_if_local_link_was_not_saved(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    db_path = tmp_path / "calendar.sqlite3"
    event = _make_event(db_path)
    service = FakeGoogleService()
    service.event_resource.search_results = [{"id": "google-existing-event"}]
    monkeypatch.setattr(google_calendar, "_get_google_service", lambda: service)

    result = google_calendar.sync_event_to_google(event, db_path=db_path)

    assert result == {
        "status": "already_synced",
        "google_event_id": "google-existing-event",
        "reminder_minutes": 10,
    }
    assert service.event_resource.insert_calls == []
    assert service.event_resource.patch_calls[0]["eventId"] == "google-existing-event"
    assert get_google_calendar_link(event["id"], db_path=db_path)[
        "google_event_id"
    ] == "google-existing-event"


def test_bulk_sync_copies_all_local_events_and_skips_them_on_retry(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    db_path = tmp_path / "calendar.sqlite3"
    _make_event(db_path, "Study session one")
    _make_event(db_path, "Study session two")
    service = FakeGoogleService()
    monkeypatch.setattr(google_calendar, "_get_google_service", lambda: service)

    first_result = google_calendar.sync_all_local_events(db_path=db_path)
    second_result = google_calendar.sync_all_local_events(db_path=db_path)

    assert first_result["synced"] == 2
    assert first_result["failed"] == 0
    assert first_result["reminders_set"] == 2
    assert second_result["synced"] == 0
    assert second_result["already_synced"] == 2
    assert second_result["reminders_set"] == 2
    assert len(service.event_resource.insert_calls) == 2
    assert len(service.event_resource.patch_calls) == 2


def test_event_stays_local_when_google_calendar_is_not_connected(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    db_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(
        calendar_tool,
        "get_google_calendar_status",
        lambda: {"client_secrets_configured": False, "connected": False},
    )

    event = calendar_tool.create_event(
        "Local-only session",
        "2026-11-23T18:00:00+05:30",
        "2026-11-23T19:00:00+05:30",
        db_path=db_path,
    )

    assert event["google_calendar_sync"] == {"status": "not_connected"}


def test_local_event_is_kept_when_google_sync_fails(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    db_path = tmp_path / "calendar.sqlite3"
    monkeypatch.setattr(
        calendar_tool,
        "get_google_calendar_status",
        lambda: {"client_secrets_configured": True, "connected": True},
    )

    def fail_sync(*args: Any, **kwargs: Any) -> dict[str, Any]:
        raise RuntimeError("temporary API failure")

    monkeypatch.setattr(calendar_tool, "sync_event_to_google", fail_sync)

    event = calendar_tool.create_event(
        "Retryable session",
        "2026-11-23T18:00:00+05:30",
        "2026-11-23T19:00:00+05:30",
        db_path=db_path,
    )

    assert event["google_calendar_sync"]["status"] == "failed"
    assert event["google_calendar_sync"]["message"].startswith("RuntimeError:")
    assert event["id"] > 0
    assert calendar_tool.get_event(event["id"], db_path=db_path) is not None
