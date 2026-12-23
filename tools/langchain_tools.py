"""LangChain wrappers around the plain Python PDF, task, and calendar tools."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal

from langchain.tools import tool

from tools.calendar_tool import (
    create_event,
    delete_event,
    get_event,
    list_events,
)
from tools.document_tool import read_document
from tools.pdf_tool import read_pdf
from tools.rag_tool import retrieve_document
from tools.image_tool import analyze_image
from tools.task_tool import (
    create_task,
    delete_task,
    get_task,
    list_tasks,
    update_task,
)


def _run_tool(operation: Callable[[], Any]) -> str:
    """Return a JSON success or error result without exposing a traceback."""

    try:
        result = operation()
        return json.dumps({"ok": True, "result": result}, ensure_ascii=False, default=str)
    except Exception as exc:
        return json.dumps(
            {
                "ok": False,
                "error": str(exc),
                "error_type": type(exc).__name__,
            },
            ensure_ascii=False,
        )


@tool("read_pdf")
def read_pdf_tool(file_path: str, max_pages: int | None = None) -> str:
    """Extract selectable text from a PDF path such as data/syllabus.pdf.

    Args:
        file_path: Path to the user's PDF file.
        max_pages: Optional positive page limit for shorter previews.
    """

    return _run_tool(lambda: read_pdf(file_path=file_path, max_pages=max_pages))


@tool("analyze_image")
def analyze_image_tool(file_path: str, question: str) -> str:
    """Analyze an uploaded image and answer a question about what it shows.

    Args:
        file_path: Path of the attached image under data/images/.
        question: The user's question or requested analysis of the image.
    """

    return _run_tool(
        lambda: analyze_image(file_path=file_path, question=question)
    )


@tool("read_document")
def read_document_tool(
    file_path: str,
    max_chars: int = 30_000,
) -> str:
    """Read an uploaded PDF, DOCX, TXT, or Markdown document for analysis.

    Args:
        file_path: Path to the attached document under data/documents/.
        max_chars: Optional character limit for extracted text, up to 100000.
    """

    return _run_tool(
        lambda: read_document(file_path=file_path, max_chars=max_chars)
    )


@tool("retrieve_document")
def retrieve_document_tool(
    file_path: str,
    question: str,
    top_k: int = 5,
    overview: bool = False,
) -> str:
    """Retrieve relevant passages from an uploaded document or selected PDF.

    Use this tool for questions about a document. Set overview=true for a
    summary, overview, or main-points request so passages are sampled across
    the document. For a specific question, leave overview=false to rank chunks
    with BM25 sparse keyword retrieval.

    Args:
        file_path: Exact document path under data/, supplied by the app.
        question: The user's question or requested summary of the document.
        top_k: Number of relevant passages to return, from 1 to 8.
        overview: Whether to sample passages across the whole document.
    """

    return _run_tool(
        lambda: retrieve_document(
            file_path=file_path,
            question=question,
            top_k=top_k,
            overview=overview,
        )
    )


@tool("create_task")
def create_task_tool(
    title: str,
    description: str = "",
    task_type: Literal["study", "personal", "work", "habit"] = "study",
    priority: Literal["low", "medium", "high"] = "medium",
    due_date: str | None = None,
) -> str:
    """Save a typed task with a priority and optional YYYY-MM-DD due date.

    Args:
        title: Short task name.
        description: Optional details.
        task_type: Choose study, personal, work, or habit.
        priority: Choose low, medium, or high.
        due_date: Optional date in YYYY-MM-DD format.
    """

    return _run_tool(
        lambda: create_task(
            title=title,
            description=description,
            task_type=task_type,
            priority=priority,
            due_date=due_date,
        )
    )


@tool("get_task")
def get_task_tool(task_id: int) -> str:
    """Fetch a saved task by its numeric ID."""

    return _run_tool(lambda: get_task(task_id=task_id))


@tool("list_tasks")
def list_tasks_tool(
    status: Literal["todo", "done"] | None = None,
    task_type: Literal["study", "personal", "work", "habit"] | None = None,
) -> str:
    """List saved tasks, optionally filtering by status and type."""

    return _run_tool(lambda: list_tasks(status=status, task_type=task_type))


@tool("update_task")
def update_task_tool(
    task_id: int,
    title: str | None = None,
    description: str | None = None,
    priority: Literal["low", "medium", "high"] | None = None,
    status: Literal["todo", "done"] | None = None,
    task_type: Literal["study", "personal", "work", "habit"] | None = None,
    due_date: str | None = None,
) -> str:
    """Update supplied fields on a saved task; leave other fields unchanged."""

    updates = {
        "title": title,
        "description": description,
        "priority": priority,
        "status": status,
        "task_type": task_type,
        "due_date": due_date,
    }
    updates = {name: value for name, value in updates.items() if value is not None}
    if not updates:
        return json.dumps(
            {"ok": False, "error": "Provide at least one field to update."}
        )
    return _run_tool(lambda: update_task(task_id=task_id, updates=updates))


@tool("delete_task")
def delete_task_tool(task_id: int) -> str:
    """Delete a saved task by ID; linked events remain without a task link."""

    return _run_tool(lambda: delete_task(task_id=task_id))


@tool("create_event")
def create_event_tool(
    title: str,
    start_time: str,
    end_time: str,
    task_id: int | None = None,
) -> str:
    """Save a local event and sync it to Google Calendar if the user connected it.

    Args:
        title: Short event name.
        start_time: ISO 8601 start date-time, including a timezone offset when known.
        end_time: ISO 8601 end date-time, including a timezone offset when known.
        task_id: Optional ID of a related task.
    """

    return _run_tool(
        lambda: create_event(
            title=title,
            start_time=start_time,
            end_time=end_time,
            task_id=task_id,
        )
    )


@tool("get_event")
def get_event_tool(event_id: int) -> str:
    """Fetch a saved calendar event by its numeric ID."""

    return _run_tool(lambda: get_event(event_id=event_id))


@tool("list_events")
def list_events_tool() -> str:
    """List saved calendar events in start-time order."""

    return _run_tool(list_events)


@tool("delete_event")
def delete_event_tool(event_id: int) -> str:
    """Delete a local event and its linked Google event when one exists."""

    return _run_tool(lambda: delete_event(event_id=event_id))


LANGCHAIN_TOOLS = [
    read_pdf_tool,
    analyze_image_tool,
    read_document_tool,
    retrieve_document_tool,
    create_task_tool,
    get_task_tool,
    list_tasks_tool,
    update_task_tool,
    delete_task_tool,
    create_event_tool,
    get_event_tool,
    list_events_tool,
    delete_event_tool,
]
