"""Optional Google Calendar availability reads and app-event synchronization."""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from config import load_settings
from db.database import (
    get_google_calendar_link,
    list_events,
    record_google_calendar_link,
)

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
GOOGLE_CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
GOOGLE_CALENDAR_SCOPES = [GOOGLE_CALENDAR_SCOPE]
GOOGLE_CALENDAR_ID = "primary"
GOOGLE_REMINDER_MINUTES = 10
LOCAL_EVENT_PROPERTY = "agentic_task_assistant_event_id"


class GoogleCalendarError(RuntimeError):
    """Raised when Google Calendar cannot complete an operation."""


class GoogleCalendarSetupError(GoogleCalendarError):
    """Raised when Google Calendar credentials or packages are not configured."""


def _configured_path(environment_name: str, default: str) -> Path:
    """Resolve a configured path relative to the project when needed."""

    load_settings()  # Also loads this project's local .env file.
    raw_path = os.getenv(environment_name, default).strip() or default
    path = Path(raw_path).expanduser()
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _client_secrets_path() -> Path:
    return _configured_path(
        "GOOGLE_CALENDAR_CLIENT_SECRETS_FILE",
        "data/google_oauth_client.json",
    )


def _token_path() -> Path:
    return _configured_path(
        "GOOGLE_CALENDAR_TOKEN_FILE",
        "data/google_calendar_token.json",
    )


def get_google_calendar_status() -> dict[str, bool]:
    """Return local setup status without making a network request."""

    return {
        "client_secrets_configured": _client_secrets_path().is_file(),
        "connected": _token_path().is_file(),
    }


def _save_credentials(credentials: Any) -> None:
    """Persist an OAuth token locally; token files live under ignored data/."""

    token_path = _token_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(credentials.to_json(), encoding="utf-8")


def connect_google_calendar() -> None:
    """Open Google's consent flow and save an authorized local token."""

    secrets_path = _client_secrets_path()
    if not secrets_path.is_file():
        raise GoogleCalendarSetupError(
            "Google OAuth credentials were not found. Put the downloaded Desktop "
            "OAuth JSON at data/google_oauth_client.json or set "
            "GOOGLE_CALENDAR_CLIENT_SECRETS_FILE in .env."
        )

    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise GoogleCalendarSetupError(
            "Google Calendar packages are missing. Install requirements.txt first."
        ) from exc

    try:
        flow = InstalledAppFlow.from_client_secrets_file(
            str(secrets_path), GOOGLE_CALENDAR_SCOPES
        )
        credentials = flow.run_local_server(
            host="localhost",
            port=0,
            open_browser=True,
            access_type="offline",
            prompt="consent",
            success_message=(
                "Google Calendar is connected. You can close this browser tab."
            ),
        )
        _save_credentials(credentials)
    except GoogleCalendarError:
        raise
    except Exception as exc:
        logger.exception("Google Calendar authorization failed.")
        raise GoogleCalendarError(
            "Google authorization did not finish. Check the OAuth setup and try again."
        ) from exc


def disconnect_google_calendar() -> bool:
    """Remove this app's local Google token; Google Calendar events remain."""

    token_path = _token_path()
    if not token_path.exists():
        return False
    token_path.unlink()
    return True


def _get_google_credentials() -> Any:
    """Load and refresh the locally authorized Google credentials."""

    secrets_path = _client_secrets_path()
    if not secrets_path.is_file():
        raise GoogleCalendarSetupError(
            "Google OAuth credentials are missing. Add the Desktop OAuth JSON file."
        )

    token_path = _token_path()
    if not token_path.is_file():
        raise GoogleCalendarSetupError(
            "Google Calendar is not connected yet. Use Connect Google Calendar first."
        )

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise GoogleCalendarSetupError(
            "Google Calendar packages are missing. Install requirements.txt first."
        ) from exc

    try:
        credentials = Credentials.from_authorized_user_file(
            str(token_path), GOOGLE_CALENDAR_SCOPES
        )
        if credentials.valid:
            return credentials
        if credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())
            _save_credentials(credentials)
            return credentials
    except Exception as exc:
        logger.exception("Could not load or refresh the Google Calendar token.")
        raise GoogleCalendarError(
            "Google Calendar authorization expired or was revoked. Reconnect it."
        ) from exc

    raise GoogleCalendarError(
        "Google Calendar authorization is no longer valid. Reconnect it."
    )


def _get_google_service() -> Any:
    """Build the Google Calendar API client using the saved OAuth token."""

    credentials = _get_google_credentials()
    try:
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GoogleCalendarSetupError(
            "Google Calendar packages are missing. Install requirements.txt first."
        ) from exc
    return build("calendar", "v3", credentials=credentials, cache_discovery=False)


def list_google_calendar_events(
    start_time: datetime,
    end_time: datetime,
) -> list[dict[str, Any]]:
    """Read busy events from the primary calendar within a time window."""

    local_start = start_time.astimezone()
    local_end = end_time.astimezone()
    if local_end <= local_start:
        raise ValueError("end_time must be later than start_time.")

    service = _get_google_service()
    events: list[dict[str, Any]] = []
    page_token: str | None = None
    while True:
        page = (
            service.events()
            .list(
                calendarId=GOOGLE_CALENDAR_ID,
                timeMin=local_start.isoformat(timespec="seconds"),
                timeMax=local_end.isoformat(timespec="seconds"),
                singleEvents=True,
                orderBy="startTime",
                maxResults=2500,
                pageToken=page_token,
            )
            .execute()
        )
        for item in page.get("items", []):
            if item.get("status") == "cancelled" or item.get("transparency") == "transparent":
                continue
            try:
                start_info = item["start"]
                end_info = item["end"]
                if start_info.get("dateTime"):
                    event_start = datetime.fromisoformat(
                        start_info["dateTime"].replace("Z", "+00:00")
                    ).astimezone()
                    event_end = datetime.fromisoformat(
                        end_info["dateTime"].replace("Z", "+00:00")
                    ).astimezone()
                else:
                    event_start = datetime.combine(
                        date.fromisoformat(start_info["date"]), time.min
                    ).astimezone()
                    event_end = datetime.combine(
                        date.fromisoformat(end_info["date"]), time.min
                    ).astimezone()
            except (KeyError, TypeError, ValueError) as exc:
                logger.warning(
                    "Skipping Google Calendar event with unreadable times (%s).",
                    type(exc).__name__,
                )
                continue

            events.append(
                {
                    "id": item.get("id", ""),
                    "title": item.get("summary") or "Busy",
                    "start_time": event_start.isoformat(timespec="seconds"),
                    "end_time": event_end.isoformat(timespec="seconds"),
                    "task_id": None,
                }
            )
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    return events


def _set_google_popup_reminder(service: Any, google_event_id: str) -> None:
    """Set a popup reminder ten minutes before a Google Calendar event."""

    service.events().patch(
        calendarId=GOOGLE_CALENDAR_ID,
        eventId=google_event_id,
        body={
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": GOOGLE_REMINDER_MINUTES}
                ],
            }
        },
    ).execute()


def _sync_event_with_service(
    service: Any,
    event: dict[str, Any],
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Create one remote event, reusing a saved link or remote marker if present."""

    local_event_id = int(event["id"])
    saved_link = get_google_calendar_link(local_event_id, db_path=db_path)
    if saved_link:
        _set_google_popup_reminder(service, saved_link["google_event_id"])
        return {
            "status": "already_synced",
            "google_event_id": saved_link["google_event_id"],
            "reminder_minutes": GOOGLE_REMINDER_MINUTES,
        }

    private_property = f"{LOCAL_EVENT_PROPERTY}={local_event_id}"
    existing_result = (
        service.events()
        .list(
            calendarId=GOOGLE_CALENDAR_ID,
            privateExtendedProperty=private_property,
            maxResults=1,
        )
        .execute()
    )
    existing_items = existing_result.get("items", [])
    if existing_items:
        google_event_id = existing_items[0]["id"]
        record_google_calendar_link(local_event_id, google_event_id, db_path=db_path)
        _set_google_popup_reminder(service, google_event_id)
        return {
            "status": "already_synced",
            "google_event_id": google_event_id,
            "reminder_minutes": GOOGLE_REMINDER_MINUTES,
        }

    event_body = {
        "summary": event["title"],
        "start": {"dateTime": event["start_time"]},
        "end": {"dateTime": event["end_time"]},
        "reminders": {
            "useDefault": False,
            "overrides": [
                {"method": "popup", "minutes": GOOGLE_REMINDER_MINUTES}
            ],
        },
        "extendedProperties": {
            "private": {LOCAL_EVENT_PROPERTY: str(local_event_id)}
        },
    }
    created = (
        service.events()
        .insert(calendarId=GOOGLE_CALENDAR_ID, body=event_body)
        .execute()
    )
    google_event_id = created.get("id")
    if not google_event_id:
        raise GoogleCalendarError(
            "Google Calendar created an event but returned no event ID."
        )

    record_google_calendar_link(local_event_id, google_event_id, db_path=db_path)
    return {
        "status": "synced",
        "google_event_id": google_event_id,
        "html_link": created.get("htmlLink"),
        "reminder_minutes": GOOGLE_REMINDER_MINUTES,
    }


def sync_event_to_google(
    event: dict[str, Any],
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Sync one local event to the primary Google Calendar without duplicating it."""

    return _sync_event_with_service(_get_google_service(), event, db_path=db_path)


def sync_all_local_events(db_path: str | Path | None = None) -> dict[str, Any]:
    """Copy all not-yet-synced local events to the connected Google Calendar."""

    service = _get_google_service()
    all_events = list_events(db_path=db_path)
    results: list[dict[str, Any]] = []

    for event in all_events:
        try:
            result = _sync_event_with_service(service, event, db_path=db_path)
            results.append({"event_id": event["id"], **result})
        except Exception as exc:
            logger.exception(
                "Could not sync local event %s to Google Calendar.", event["id"]
            )
            results.append(
                {
                    "event_id": event["id"],
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )

    return {
        "total_events": len(all_events),
        "synced": sum(row["status"] == "synced" for row in results),
        "already_synced": sum(row["status"] == "already_synced" for row in results),
        "reminders_set": sum(
            row["status"] in {"synced", "already_synced"} for row in results
        ),
        "failed": sum(row["status"] == "failed" for row in results),
        "results": results,
    }


def delete_google_event_for_local_event(
    local_event_id: int,
    db_path: str | Path | None = None,
) -> bool:
    """Delete a linked Google event before its local calendar row is removed."""

    link = get_google_calendar_link(local_event_id, db_path=db_path)
    if not link:
        return False

    service = _get_google_service()
    try:
        service.events().delete(
            calendarId=GOOGLE_CALENDAR_ID,
            eventId=link["google_event_id"],
        ).execute()
    except Exception as exc:
        status_code = getattr(getattr(exc, "resp", None), "status", None)
        if status_code not in {404, 410}:
            logger.exception(
                "Could not delete Google Calendar event for local event %s.",
                local_event_id,
            )
            raise GoogleCalendarError(
                "The linked Google Calendar event could not be deleted. "
                "The local event was kept."
            ) from exc
    return True
