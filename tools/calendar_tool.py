"""Plain Python functions for creating and managing saved calendar events."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from db.database import (
    EventRecord,
    create_event as _create_event,
    delete_event as _delete_event,
    get_google_calendar_link,
    get_event as _get_event,
    list_events as _list_events,
)
from integrations.google_calendar import (
    delete_google_event_for_local_event,
    get_google_calendar_status,
    sync_event_to_google,
)

logger = logging.getLogger(__name__)


def create_event(
    title: str,
    start_time: str | datetime,
    end_time: str | datetime,
    task_id: int | None = None,
    db_path: str | Path | None = None,
) -> EventRecord:
    """Save locally and sync to Google Calendar when the user connected it."""

    event = _create_event(
        title=title,
        start_time=start_time,
        end_time=end_time,
        task_id=task_id,
        db_path=db_path,
    )
    if not get_google_calendar_status()["connected"]:
        return {**event, "google_calendar_sync": {"status": "not_connected"}}

    try:
        sync_result = sync_event_to_google(event, db_path=db_path)
    except Exception as exc:
        logger.exception("The local event was saved, but Google sync failed.")
        return {
            **event,
            "google_calendar_sync": {
                "status": "failed",
                "message": f"{type(exc).__name__}: {exc}",
            },
        }
    return {**event, "google_calendar_sync": sync_result}


def get_event(
    event_id: int,
    db_path: str | Path | None = None,
) -> EventRecord | None:
    """Return one saved event, or None when its ID does not exist."""

    return _get_event(event_id=event_id, db_path=db_path)


def list_events(db_path: str | Path | None = None) -> list[EventRecord]:
    """List saved events in start-time order."""

    return _list_events(db_path=db_path)


def delete_event(event_id: int, db_path: str | Path | None = None) -> bool:
    """Delete a calendar event and return True if it existed."""

    if get_google_calendar_link(event_id, db_path=db_path):
        delete_google_event_for_local_event(event_id, db_path=db_path)
    return _delete_event(event_id=event_id, db_path=db_path)
