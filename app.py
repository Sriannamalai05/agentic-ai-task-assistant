"""Streamlit presentation layer for Agentic AI Task Assistant."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import streamlit as st
import streamlit.components.v1 as components

from agent.agent import build_agent
from agent.logging_callback import invoke_agent_with_logging
from agent.prompts import build_system_prompt
from config import load_settings, require_openai_api_key
from db.database import add_log, initialize_database, list_logs
from integrations.google_calendar import (
    connect_google_calendar,
    disconnect_google_calendar,
    get_google_calendar_status,
    list_google_calendar_events,
    sync_all_local_events,
)
from tools.calendar_tool import create_event, list_events
from tools.document_tool import (
    MAX_DOCUMENT_BYTES,
    SUPPORTED_DOCUMENT_EXTENSIONS,
)
from tools.image_tool import MAX_IMAGE_BYTES, SUPPORTED_IMAGE_MIME_TYPES
from tools.task_tool import list_tasks, update_task

logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
ROBOT_AVATAR_PATH = PROJECT_ROOT / "assets" / "robot_avatar.svg"
USER_AVATAR_PATH = PROJECT_ROOT / "assets" / "user_avatar.svg"

SUGGESTIONS = (
    {
        "key": "summarize_pdf",
        "title": "Summarize my PDF",
        "icon": ":material/description:",
        "prompt": "Read the selected PDF and summarize its main topics in simple language.",
    },
    {
        "key": "add_task",
        "title": "Add a task",
        "icon": ":material/task_alt:",
        "prompt": "Add a task: finish Python chapter 3 by Friday.",
    },
    {
        "key": "schedule_study",
        "title": "Schedule study time",
        "icon": ":material/calendar_month:",
        "prompt": "Schedule 2 hours of study tomorrow at 6 PM.",
    },
    {
        "key": "study_plan",
        "title": "Make a study plan",
        "icon": ":material/menu_book:",
        "prompt": "Read the selected PDF and make a practical 7-day study plan.",
    },
)

INTRO_HTML_TEMPLATE = r"""
<style>
  html, body { margin: 0; padding: 0; background: transparent; }
  body { font-family: 'Segoe UI', sans-serif; }
  .wrap { display: flex; align-items: center; justify-content: center; gap: 24px;
          padding: 12px 8px; max-width: 880px; margin: 0 auto; }
  .bot { flex: 0 0 auto; animation: float 3s ease-in-out infinite; }
  @keyframes float { 0%,100% { transform: translateY(0) } 50% { transform: translateY(-8px) } }
  .eye { animation: blink 4s infinite; transform-origin: center; transform-box: fill-box; }
  @keyframes blink { 0%,92%,100% { transform: scaleY(1) } 96% { transform: scaleY(0.1) } }
  .hand { animation: wave 1.2s ease-in-out infinite; transform-origin: 0 0; transform-box: fill-box; }
  @keyframes wave { 0%,100% { transform: rotate(0deg) } 50% { transform: rotate(22deg) } }
  .bubble { position: relative; background: #FFFFFF; border: 1.5px solid #4B32B8;
            color: #263247; padding: 16px 20px; border-radius: 18px; max-width: 370px;
            min-height: 70px; font-size: 16px; line-height: 1.45;
            box-shadow: 0 8px 24px rgba(75, 50, 184, 0.10); }
  .bubble::before { content: ''; position: absolute; left: -11px; top: 28px;
                    border: 10px solid transparent; border-right-color: #4B32B8; border-left: 0; }
  .bubble::after { content: ''; position: absolute; left: -9px; top: 29px;
                   border: 9px solid transparent; border-right-color: #FFFFFF; border-left: 0; }
  .cursor { display: inline-block; width: 2px; height: 1em; background: #4B32B8;
            margin-left: 2px; vertical-align: text-bottom; animation: caret 0.8s steps(1) infinite; }
  @keyframes caret { 50% { opacity: 0 } }
  @media (max-width: 560px) {
    .wrap { flex-direction: column; gap: 4px; padding: 4px; }
    .bot { width: 112px; height: 130px; }
    .bubble { max-width: 100%; box-sizing: border-box; padding: 13px 16px; font-size: 15px; }
    .bubble::before { left: calc(50% - 9px); top: -10px; border: 9px solid transparent;
                      border-bottom-color: #4B32B8; border-top: 0; }
    .bubble::after { left: calc(50% - 8px); top: -8px; border: 8px solid transparent;
                     border-bottom-color: #FFFFFF; border-top: 0; }
  }
  @media (prefers-reduced-motion: reduce) { .bot, .eye, .hand, .cursor { animation: none; } }
</style>

<div class="wrap">
  <svg class="bot" width="130" height="150" viewBox="0 0 130 150" role="img" aria-label="Friendly robot">
    <line x1="65" y1="8" x2="65" y2="26" stroke="#4B32B8" stroke-width="4"/>
    <circle cx="65" cy="8" r="6" fill="#D94C8A"/>
    <rect x="25" y="26" width="80" height="62" rx="20" fill="#4B32B8"/>
    <rect x="35" y="38" width="60" height="38" rx="14" fill="#FFFFFF"/>
    <ellipse class="eye" cx="52" cy="57" rx="6" ry="8" fill="#263247"/>
    <ellipse class="eye" cx="78" cy="57" rx="6" ry="8" fill="#263247"/>
    <path d="M55 70 Q65 78 75 70" stroke="#4B32B8" stroke-width="3" fill="none" stroke-linecap="round"/>
    <rect x="35" y="92" width="60" height="45" rx="16" fill="#8576DA"/>
    <rect x="12" y="98" width="16" height="32" rx="8" fill="#4B32B8"/>
    <g class="hand"><rect x="102" y="86" width="16" height="32" rx="8" fill="#4B32B8"/></g>
  </svg>
  <div class="bubble"><span id="greeting"></span><span class="cursor"></span></div>
</div>

<script>
  const text = "Hi! 👋 I'm your Study Assistant. I can summarize PDFs, manage tasks, and schedule your study time.";
  const element = document.getElementById("greeting");
  const chars = Array.from(text);
  const animate = __ANIMATE__;
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!animate || reduceMotion) {
    element.textContent = text;
    document.querySelector(".cursor").style.display = "none";
  } else {
    let index = 0;
    (function typeNextCharacter() {
      if (index < chars.length) {
        element.textContent += chars[index++];
        window.setTimeout(typeNextCharacter, 32);
      }
    })();
  }
</script>
"""

st.set_page_config(
    page_title="Agentic AI Task Assistant",
    page_icon="🤖",
    layout="wide",
)


@st.cache_resource(show_spinner=False)
def _get_agent(system_prompt: str) -> Any:
    """Build the configured LangChain agent once per Streamlit process."""

    return build_agent(system_prompt=system_prompt)


def _welcome_intro_html(animate: bool) -> str:
    """Return the self-contained robot intro with optional typewriter text."""

    animation_value = "true" if animate else "false"
    return INTRO_HTML_TEMPLATE.replace("__ANIMATE__", animation_value)


def _apply_custom_css(chat_history: list[dict[str, Any]]) -> None:
    """Apply requested visual polish using stable, keyed Streamlit containers."""

    bubble_rules: list[str] = []
    for index, message in enumerate(chat_history):
        role = "user" if message.get("role") == "user" else "assistant"
        if role == "user":
            bubble_rules.append(
                f"""
                .st-key-chat_bubble_{role}_{index} {{
                    background: linear-gradient(135deg, #E7E0F8, #F5F2FC);
                    border: 1px solid #D4C9EF;
                    border-radius: 18px;
                    box-shadow: 0 5px 18px rgba(45, 37, 91, 0.07);
                    padding: 0.65rem 1rem;
                }}
                """
            )
        else:
            bubble_rules.append(
                f"""
                .st-key-chat_bubble_{role}_{index} {{
                    background: #FFFFFF;
                    border: 1px solid #ECEAF3;
                    border-radius: 18px;
                    box-shadow: 0 5px 18px rgba(45, 37, 91, 0.06);
                    padding: 0.65rem 1rem;
                }}
                """
            )

    css = """
    <style>
    .st-key-app_hero {
        background: linear-gradient(120deg, #FFFFFF 15%, #F0EBFA 100%);
        border: 1px solid #DDD4EF;
        border-radius: 24px;
        box-shadow: 0 12px 34px rgba(70, 55, 135, 0.10);
        margin: 0.25rem 0 1.1rem 0;
        padding: 1.35rem 1.7rem;
    }
    .st-key-app_hero h1 {
        background: linear-gradient(90deg, #43269F 0%, #5B35B7 58%, #813184 100%);
        background-clip: text;
        -webkit-background-clip: text;
        color: transparent;
        -webkit-text-fill-color: transparent;
        letter-spacing: -0.04em;
        margin: 0.1rem 0 0.25rem 0;
    }
    .st-key-app_hero .robot-brand-lockup {
        align-items: center;
        display: flex;
        gap: 1rem;
    }
    .st-key-app_hero .robot-brand-mark {
        align-items: center;
        background: linear-gradient(145deg, #7056D2, #4B32B8 55%, #332177);
        border: 1px solid rgba(255, 255, 255, 0.65);
        border-radius: 20px;
        box-shadow: 0 8px 20px rgba(75, 50, 184, 0.28);
        display: flex;
        flex: 0 0 64px;
        height: 64px;
        justify-content: center;
        width: 64px;
    }
    .st-key-app_hero .robot-brand-mark svg {
        height: 40px;
        width: 40px;
    }
    .st-key-app_hero .robot-brand-copy p {
        margin: 0;
    }
    .st-key-app_hero .robot-brand-copy .brand-eyebrow {
        color: #4B32B8;
        font-size: 0.72rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        margin-bottom: 0.2rem;
    }
    .st-key-app_hero .robot-brand-copy h1 {
        margin: 0;
    }
    .st-key-app_hero .robot-brand-copy .brand-description {
        color: #536074;
        margin-top: 0.3rem;
    }
    .st-key-welcome_panel {
        background: linear-gradient(145deg, #FFFFFF, #FBF9FF);
        border: 1px solid #ECE7F7;
        border-radius: 22px;
        box-shadow: 0 12px 30px rgba(61, 48, 112, 0.08);
        padding: 1rem;
        text-align: center;
    }
    .st-key-welcome_panel h2 {
        font-size: 1.5rem;
        margin-bottom: 0.25rem;
    }
    .st-key-active_pdf_card {
        background: #FFFFFF;
        border: 1px solid #E8E2F4;
        border-radius: 15px;
        box-shadow: 0 5px 16px rgba(61, 48, 112, 0.08);
        padding: 0.55rem 0.75rem;
    }
    .st-key-task_panel, .st-key-schedule_panel {
        background: #FFFFFF;
        border: 1px solid #ECEAF3;
        border-radius: 18px;
        box-shadow: 0 8px 24px rgba(45, 37, 91, 0.06);
        padding: 0.8rem;
    }
    .st-key-intro_suggestion_button_summarize_pdf button,
    .st-key-intro_suggestion_button_add_task button,
    .st-key-intro_suggestion_button_schedule_study button {
        background: #FFFFFF;
        border: 1px solid #D4C9EF;
        border-radius: 15px;
        box-shadow: 0 5px 16px rgba(45, 37, 91, 0.05);
        color: #263247;
        font-size: 0.9rem;
        font-weight: 600;
        justify-content: flex-start;
        min-height: 3.2rem;
        padding: 0.55rem 0.85rem;
        transition: transform 120ms ease, box-shadow 120ms ease,
            border-color 120ms ease;
    }
    .st-key-intro_suggestion_button_summarize_pdf button:hover,
    .st-key-intro_suggestion_button_add_task button:hover,
    .st-key-intro_suggestion_button_schedule_study button:hover {
        background: #F8F6FF;
        border-color: #4B32B8;
        box-shadow: 0 7px 18px rgba(75, 50, 184, 0.14);
        transform: translateY(-1px);
    }
    .st-key-intro_suggestion_button_summarize_pdf button svg,
    .st-key-intro_suggestion_button_add_task button svg,
    .st-key-intro_suggestion_button_schedule_study button svg {
        color: #4B32B8;
        fill: #4B32B8;
    }
    .st-key-workspace_suggestion_button_summarize_pdf button,
    .st-key-workspace_suggestion_button_add_task button,
    .st-key-workspace_suggestion_button_schedule_study button {
        background: #F8F6FF;
        border: 1px solid #CFC5E5;
        border-radius: 10px;
        color: #43269F;
        font-size: 0.82rem;
        font-weight: 600;
        justify-content: flex-start;
        min-height: 2.2rem;
        padding: 0.25rem 0.6rem;
        text-align: left;
        transition: transform 120ms ease, box-shadow 120ms ease;
    }
    .st-key-workspace_suggestion_button_summarize_pdf button:hover,
    .st-key-workspace_suggestion_button_add_task button:hover,
    .st-key-workspace_suggestion_button_schedule_study button:hover {
        box-shadow: 0 5px 14px rgba(75, 50, 184, 0.16);
        transform: translateY(-1px);
    }
    .st-key-chat_history_panel { padding-top: 0.85rem; }
    .st-key-chat_input { margin-top: 0.75rem; }
    @media (max-width: 760px) {
        .st-key-app_hero { padding: 1rem; border-radius: 18px; }
        .st-key-welcome_panel { padding: 1rem; }
        .st-key-app_hero .robot-brand-lockup { align-items: flex-start; gap: 0.75rem; }
        .st-key-app_hero .robot-brand-mark { border-radius: 15px; flex-basis: 52px; height: 52px; width: 52px; }
        .st-key-app_hero .robot-brand-mark svg { height: 33px; width: 33px; }
    }
    </style>
    """
    # Keep generated chat bubble rules inside the style tag so Streamlit does
    # not render the CSS source as visible page text.
    css_with_bubbles = css.replace(
        "</style>", "\n" + "\n".join(bubble_rules) + "\n</style>"
    )
    st.markdown(css_with_bubbles, unsafe_allow_html=True)


def _save_pdf_upload(uploaded_file: Any) -> Path:
    """Save a PDF under data/ without trusting the uploaded filename path."""

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    filename = Path(str(uploaded_file.name)).name
    if not filename or Path(filename).suffix.lower() != ".pdf":
        raise ValueError("Please choose a file with a .pdf extension.")

    content = uploaded_file.getvalue()
    target = DATA_DIR / filename
    if target.exists():
        if target.read_bytes() == content:
            return target
        target = DATA_DIR / f"{target.stem}_{uuid4().hex[:8]}{target.suffix}"
    target.write_bytes(content)
    return target


def _save_image_upload(uploaded_file: Any) -> tuple[str, str]:
    """Save one supported chat image and return its relative path and name."""

    filename = Path(str(uploaded_file.name)).name
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_IMAGE_MIME_TYPES:
        raise ValueError("Choose a PNG, JPG, JPEG, or WEBP image.")

    content_type = str(getattr(uploaded_file, "type", "") or "").lower()
    if content_type and content_type != SUPPORTED_IMAGE_MIME_TYPES[suffix]:
        raise ValueError("The uploaded image type does not match its file extension.")

    content = uploaded_file.getvalue()
    if not content:
        raise ValueError("The selected image is empty.")
    if len(content) > MAX_IMAGE_BYTES:
        raise ValueError("Images must be 20 MB or smaller.")

    image_dir = DATA_DIR / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    destination = image_dir / f"{uuid4().hex}{suffix}"
    destination.write_bytes(content)
    relative_path = destination.relative_to(PROJECT_ROOT).as_posix()
    return relative_path, filename


def _save_document_upload(uploaded_file: Any) -> tuple[str, str]:
    """Save one supported chat document and return its relative path and name."""

    filename = Path(str(uploaded_file.name)).name
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise ValueError("Choose a PDF, DOCX, TXT, or MD document.")

    content = uploaded_file.getvalue()
    if not content:
        raise ValueError("The selected document is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise ValueError("Documents must be 20 MB or smaller.")

    document_dir = DATA_DIR / "documents"
    document_dir.mkdir(parents=True, exist_ok=True)
    destination = document_dir / f"{uuid4().hex}{suffix}"
    destination.write_bytes(content)
    relative_path = destination.relative_to(PROJECT_ROOT).as_posix()
    return relative_path, filename


def _format_file_size(size_bytes: int) -> str:
    """Return a compact human-readable file size."""

    value = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def _next_step_no(session_id: str) -> int:
    """Return the next step number in a session's execution log."""

    try:
        rows = list_logs(session_id)
        return max((int(row["step_no"]) for row in rows), default=0) + 1
    except Exception:
        logger.exception("Could not read execution log steps for the current session.")
        return 1


def _write_session_log(
    session_id: str,
    actor: str,
    action: str,
    input_value: object,
    output_value: object,
) -> None:
    """Save a UI-level log entry without interrupting a chat turn on log errors."""

    try:
        add_log(
            session_id=session_id,
            step_no=_next_step_no(session_id),
            actor=actor,
            action=action,
            input_value=input_value,
            output_value=output_value,
        )
    except Exception:
        logger.exception("Could not write a %s event to the execution log.", actor)


def _assistant_text(result: Any) -> str:
    """Extract readable text from the agent's final LangGraph message."""

    messages = result.get("messages", []) if isinstance(result, dict) else []
    if not messages:
        return "The assistant completed the request without a text response."

    content = getattr(messages[-1], "content", messages[-1])
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        text_parts = [
            item["text"]
            for item in content
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ]
        if text_parts:
            return "\n".join(text_parts)
    return str(content)


def _friendly_agent_error(error: Exception) -> str:
    """Return a useful error without exposing credentials or raw tracebacks."""

    if isinstance(error, RuntimeError) and "OPENAI_API_KEY is missing" in str(error):
        return "The OpenAI API key is not configured. Add it to the project's local .env file."
    return (
        f"I couldn't complete that request ({type(error).__name__}). "
        "Check the configured model and try again."
    )


def _transcribe_voice_message(audio: Any) -> str:
    """Transcribe a Streamlit WAV recording with OpenAI Whisper."""

    from openai import OpenAI

    api_key = require_openai_api_key(load_settings())
    client = OpenAI(api_key=api_key)
    filename = getattr(audio, "name", None) or "voice-message.wav"
    content_type = getattr(audio, "type", None) or "audio/wav"
    audio_file = (filename, audio.getvalue(), content_type)
    response = client.audio.transcriptions.create(
        model="whisper-1",
        file=audio_file,
    )
    return response.text.strip()


def _format_event_time(value: str) -> str:
    """Display stored UTC event times in the computer's local timezone."""

    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone().strftime("%b %d, %Y · %I:%M %p %Z")
    except (AttributeError, TypeError, ValueError):
        return value


def _render_log_value(value: str) -> None:
    """Render a log field as JSON when possible, otherwise as plain text."""

    if not value:
        st.caption("(empty)")
        return
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        st.code(str(value), language="text")
    else:
        st.json(decoded)


def _toast_successful_creations(session_id: str, previous_log_ids: set[int]) -> None:
    """Show lightweight confirmation when this turn creates tasks or events."""

    try:
        new_rows = [
            row
            for row in list_logs(session_id)
            if row["id"] not in previous_log_ids and row["actor"] == "TOOL"
        ]
    except Exception:
        logger.exception("Could not inspect tool results for success toasts.")
        return

    created_tasks = 0
    created_events = 0
    for row in new_rows:
        try:
            tool_output = json.loads(row["output"])
        except (TypeError, json.JSONDecodeError):
            continue
        if tool_output.get("status") != "success":
            continue
        if row["action"] == "create_task":
            created_tasks += 1
        elif row["action"] == "create_event":
            created_events += 1

    if created_tasks:
        st.toast(
            f"Created {created_tasks} task" + ("s" if created_tasks != 1 else ""),
            icon=":material/check_circle:",
        )
    if created_events:
        st.toast(
            f"Scheduled {created_events} event" + ("s" if created_events != 1 else ""),
            icon=":material/event_available:",
        )


def _save_task_status(task_id: int, title: str, status: str) -> None:
    """Update a task from the task panel and record the UI action."""

    try:
        updated = update_task(task_id, {"status": status})
        if updated is None:
            st.warning("That task could not be found. Refresh the task list and try again.")
            return

        _write_session_log(
            st.session_state.session_id,
            actor="USER",
            action="task_status_change",
            input_value={"task_id": task_id, "title": title, "status": status},
            output_value={"status": "saved"},
        )
        _write_session_log(
            st.session_state.session_id,
            actor="LOG",
            action="task_status_persisted",
            input_value={"task_id": task_id},
            output_value={"status": status},
        )
        st.toast("Task updated", icon=":material/check_circle:")
        st.rerun()
    except Exception as exc:
        logger.exception("Could not update task status from the task panel.")
        st.error(f"The task could not be updated ({type(exc).__name__}).")


def _save_task_details(
    task_id: int,
    title: str,
    priority: str,
    due_date: date | None,
) -> None:
    """Save a task's priority and deadline from the task board."""

    due_date_value = due_date.isoformat() if due_date else None
    try:
        updated = update_task(
            task_id,
            {"priority": priority, "due_date": due_date_value},
        )
        if updated is None:
            st.warning("That task could not be found. Refresh the task list and try again.")
            return

        _write_session_log(
            st.session_state.session_id,
            actor="USER",
            action="task_deadline_priority_updated",
            input_value={
                "task_id": task_id,
                "title": title,
                "priority": priority,
                "due_date": due_date_value,
            },
            output_value={"status": "saved"},
        )
        _write_session_log(
            st.session_state.session_id,
            actor="LOG",
            action="task_details_persisted",
            input_value={"task_id": task_id},
            output_value={
                "priority": priority,
                "due_date": due_date_value,
            },
        )
        st.toast("Task details saved", icon=":material/check_circle:")
        st.rerun()
    except Exception as exc:
        logger.exception("Could not update task priority or deadline.")
        st.error(f"Task details could not be saved ({type(exc).__name__}).")


def _task_due_date(task: dict[str, Any]) -> date | None:
    """Parse a task deadline, returning None when it is absent or invalid."""

    value = task.get("due_date")
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        logger.warning("Task %s has an invalid due date.", task.get("id"))
        return None


def _task_deadline_label(
    task: dict[str, Any],
    today: date | None = None,
) -> tuple[str, str]:
    """Return a short deadline label and its badge color."""

    due_date = _task_due_date(task)
    if due_date is None:
        return "No deadline", "gray"

    days_remaining = (due_date - (today or datetime.now().astimezone().date())).days
    if days_remaining < 0:
        overdue_days = abs(days_remaining)
        unit = "day" if overdue_days == 1 else "days"
        return f"Overdue by {overdue_days} {unit}", "red"
    if days_remaining == 0:
        return "Due today", "orange"
    if days_remaining == 1:
        return "Due tomorrow", "orange"
    if days_remaining <= 7:
        return f"Due in {days_remaining} days", "blue"
    return f"Due {due_date.strftime('%b %d, %Y')}", "gray"


def _render_task_card(task: dict[str, Any], next_status: str) -> None:
    """Render one task with deadline, priority, and status controls."""

    with st.container(border=True, key=f"task_card_{task['id']}"):
        st.markdown(f"**{task['title']}**")
        st.caption(f"{str(task.get('task_type', 'study')).title()} task")
        current_due_date = _task_due_date(task)
        priority = str(task.get("priority", "medium")).lower()
        priority_color = {"high": "red", "medium": "orange", "low": "blue"}.get(
            priority, "gray"
        )
        st.badge(f"{priority.title()} priority", color=priority_color)
        if next_status == "todo":
            deadline_label = (
                f"Due {current_due_date.strftime('%b %d, %Y')}"
                if current_due_date
                else "No deadline"
            )
            deadline_color = "gray"
        else:
            deadline_label, deadline_color = _task_deadline_label(task)
        st.badge(deadline_label, color=deadline_color)
        if task.get("description"):
            st.write(task["description"])

        with st.expander(
            "Edit priority and deadline",
            key=f"task_details_expander_{task['id']}",
        ):
            priority_options = ["low", "medium", "high"]
            selected_priority = st.selectbox(
                "Priority",
                options=priority_options,
                index=(
                    priority_options.index(priority)
                    if priority in priority_options
                    else 1
                ),
                key=f"task_priority_{task['id']}",
            )
            has_deadline = st.checkbox(
                "Set a due date",
                value=current_due_date is not None,
                key=f"task_has_deadline_{task['id']}",
            )
            selected_due_date = st.date_input(
                "Due date",
                value=current_due_date or datetime.now().astimezone().date(),
                disabled=not has_deadline,
                key=f"task_due_date_{task['id']}",
            )
            if st.button(
                "Save changes",
                key=f"task_details_save_{task['id']}",
                icon=":material/save:",
            ):
                _save_task_details(
                    task_id=int(task["id"]),
                    title=str(task["title"]),
                    priority=selected_priority,
                    due_date=selected_due_date if has_deadline else None,
                )

        label = "Mark complete" if next_status == "done" else "Move to To Do"
        if st.button(label, key=f"task_{task['id']}_{next_status}"):
            _save_task_status(task["id"], task["title"], next_status)


def _recommend_tasks(
    tasks: list[dict[str, Any]],
    today: date | None = None,
    limit: int = 3,
) -> list[tuple[dict[str, Any], str]]:
    """Rank open tasks by deadline and priority and explain each suggestion."""

    current_day = today or datetime.now().astimezone().date()
    priority_weight = {"high": 12, "medium": 6, "low": 0}

    def deadline_for(task: dict[str, Any]) -> date | None:
        due_date = task.get("due_date")
        try:
            return date.fromisoformat(due_date) if due_date else None
        except (TypeError, ValueError):
            return None

    def score(task: dict[str, Any]) -> tuple[int, str, int]:
        due_date = deadline_for(task)
        if due_date is None:
            urgency = 10
            due_sort = "9999-12-31"
        else:
            days_remaining = (due_date - current_day).days
            if days_remaining < 0:
                urgency = 100 + min(abs(days_remaining), 30)
            elif days_remaining == 0:
                urgency = 90
            elif days_remaining <= 3:
                urgency = 78 - days_remaining * 3
            elif days_remaining <= 7:
                urgency = 60 - (days_remaining - 3) * 2
            else:
                urgency = 30
            due_sort = due_date.isoformat()

        priority = str(task.get("priority", "medium")).lower()
        rank = urgency + priority_weight.get(priority, 0)
        return (-rank, due_sort, int(task.get("id", 0)))

    recommendations: list[tuple[dict[str, Any], str]] = []
    for task in sorted(tasks, key=score)[: max(0, limit)]:
        details = [
            f"{str(task.get('priority', 'medium')).title()} priority",
            f"{str(task.get('task_type', 'study')).title()} task",
        ]
        due_date = deadline_for(task)
        if due_date is not None:
            days_remaining = (due_date - current_day).days
            if days_remaining < 0:
                details.append(f"Overdue by {abs(days_remaining)} day(s)")
            elif days_remaining == 0:
                details.append("Due today")
            elif days_remaining == 1:
                details.append("Due tomorrow")
            else:
                details.append(f"Due in {days_remaining} days")
        else:
            details.append("No due date")
        recommendations.append((task, " · ".join(details)))
    return recommendations


def _find_next_free_slot(
    cursor: datetime,
    window_end: datetime,
    session_length: timedelta,
    busy_intervals: list[tuple[datetime, datetime]],
) -> datetime | None:
    """Find the next continuous work slot that avoids existing events."""

    for busy_start, busy_end in sorted(busy_intervals):
        if busy_end <= cursor:
            continue
        if busy_start >= window_end:
            break
        if cursor + session_length <= busy_start:
            return cursor
        if busy_end > cursor:
            cursor = busy_end
        if cursor + session_length > window_end:
            return None
    return cursor if cursor + session_length <= window_end else None


def _build_daily_plan(
    tasks: list[dict[str, Any]],
    events: list[dict[str, Any]],
    planning_date: date,
    start_time: time,
    end_time: time,
    session_minutes: int,
    break_minutes: int,
) -> tuple[list[dict[str, Any]], int, int]:
    """Place the most urgent open tasks into free local-calendar time slots."""

    if end_time <= start_time:
        raise ValueError("The finish time must be later than the start time.")
    if session_minutes < 15:
        raise ValueError("A work session must be at least 15 minutes long.")
    if break_minutes < 0:
        raise ValueError("Break length cannot be negative.")

    window_start = datetime.combine(planning_date, start_time).astimezone()
    window_end = datetime.combine(planning_date, end_time).astimezone()
    session_length = timedelta(minutes=session_minutes)
    break_length = timedelta(minutes=break_minutes)

    busy_intervals: list[tuple[datetime, datetime]] = []
    already_scheduled_task_ids: set[int] = set()
    for event in events:
        try:
            event_start = datetime.fromisoformat(
                str(event["start_time"]).replace("Z", "+00:00")
            ).astimezone()
            event_end = datetime.fromisoformat(
                str(event["end_time"]).replace("Z", "+00:00")
            ).astimezone()
        except (KeyError, TypeError, ValueError):
            logger.warning("Skipping calendar event with invalid times in daily planner.")
            continue

        task_id = event.get("task_id")
        if task_id is not None and event_start.date() == planning_date:
            try:
                already_scheduled_task_ids.add(int(task_id))
            except (TypeError, ValueError):
                logger.warning("Skipping malformed task link on a calendar event.")

        if event_end <= window_start or event_start >= window_end:
            continue
        busy_intervals.append(
            (max(event_start, window_start), min(event_end, window_end))
        )

    ranked_tasks = _recommend_tasks(tasks, today=planning_date, limit=len(tasks))
    candidates: list[tuple[dict[str, Any], str]] = []
    already_scheduled_count = 0
    for task, reason in ranked_tasks:
        try:
            task_id = int(task["id"])
        except (KeyError, TypeError, ValueError):
            logger.warning("Skipping task without a valid ID in daily planner.")
            continue
        if task_id in already_scheduled_task_ids:
            already_scheduled_count += 1
        else:
            candidates.append((task, reason))

    preview: list[dict[str, Any]] = []
    cursor = window_start
    unscheduled_count = 0
    for index, (task, reason) in enumerate(candidates):
        session_start = _find_next_free_slot(
            cursor,
            window_end,
            session_length,
            busy_intervals,
        )
        if session_start is None:
            unscheduled_count = len(candidates) - index
            break

        session_end = session_start + session_length
        task_type = str(task.get("task_type", "study")).title()
        preview.append(
            {
                "task_id": int(task["id"]),
                "task_title": str(task.get("title", "Untitled task")),
                "task_type": task_type,
                "title": f"{task_type}: {task.get('title', 'Untitled task')}",
                "start": session_start,
                "end": session_end,
                "reason": reason,
            }
        )
        busy_intervals.append((session_start, session_end))
        cursor = session_end + break_length

    return preview, unscheduled_count, already_scheduled_count


def _render_personalized_recommendations() -> None:
    """Show a small ranked list based on the user's current open tasks."""

    try:
        open_tasks = list_tasks(status="todo")
    except Exception as exc:
        logger.exception("Could not load tasks for recommendations.")
        st.info(f"Recommendations are unavailable right now ({type(exc).__name__}).")
        return

    with st.container(border=True, key="personalized_recommendations"):
        st.markdown("#### Recommended next")
        recommendations = _recommend_tasks(open_tasks)
        if not recommendations:
            st.caption(
                "No open tasks yet. Add tasks with priorities and due dates to get "
                "suggestions tailored to your workload."
            )
            return

        for index, (task, reason) in enumerate(recommendations, start=1):
            st.markdown(f"**{index}. {task['title']}**")
            st.caption(reason)


def _render_tasks() -> None:
    """Display task totals, deadline filters, and To Do / Done task cards."""

    try:
        todo_tasks = list_tasks(status="todo")
        done_tasks = list_tasks(status="done")
    except Exception as exc:
        logger.exception("Could not load tasks for the task panel.")
        st.error(f"Tasks could not be loaded ({type(exc).__name__}).")
        return

    today = datetime.now().astimezone().date()
    due_dates = [_task_due_date(task) for task in todo_tasks]
    overdue_count = sum(
        due_date is not None and due_date < today for due_date in due_dates
    )
    due_today_count = sum(due_date == today for due_date in due_dates)
    due_soon_count = sum(
        due_date is not None and today < due_date <= today + timedelta(days=7)
        for due_date in due_dates
    )
    total_column, overdue_column, today_column, soon_column = st.columns(4)
    total_column.metric("Open tasks", len(todo_tasks))
    overdue_column.metric("Overdue", overdue_count)
    today_column.metric("Due today", due_today_count)
    soon_column.metric("Due in 7 days", due_soon_count)
    if overdue_count:
        st.warning(
            f"Deadlines need attention: you have {overdue_count} overdue open "
            "task(s). Filter by Overdue to review them."
        )

    type_column, deadline_column, priority_column = st.columns(3)
    with type_column:
        selected_type = st.selectbox(
            "Task type",
            options=["All types", "Study", "Personal", "Work", "Habit"],
            key="task_type_filter",
        )
    with deadline_column:
        selected_deadline = st.selectbox(
            "Deadline",
            options=[
                "All open tasks",
                "Overdue",
                "Due today",
                "Due in next 7 days",
                "No deadline",
            ],
            key="task_deadline_filter",
        )
    with priority_column:
        selected_priority = st.selectbox(
            "Priority",
            options=["All priorities", "High", "Medium", "Low"],
            key="task_priority_filter",
        )

    type_filter = None if selected_type == "All types" else selected_type.lower()
    priority_filter = (
        None if selected_priority == "All priorities" else selected_priority.lower()
    )
    filtered_todo_tasks = []
    for task in todo_tasks:
        due_date = _task_due_date(task)
        if type_filter and task.get("task_type", "study") != type_filter:
            continue
        if priority_filter and task.get("priority", "medium") != priority_filter:
            continue
        if selected_deadline == "Overdue" and not (due_date and due_date < today):
            continue
        if selected_deadline == "Due today" and due_date != today:
            continue
        if selected_deadline == "Due in next 7 days" and not (
            due_date and today < due_date <= today + timedelta(days=7)
        ):
            continue
        if selected_deadline == "No deadline" and due_date is not None:
            continue
        filtered_todo_tasks.append(task)

    priority_order = {"high": 0, "medium": 1, "low": 2}
    filtered_todo_tasks.sort(
        key=lambda task: (
            task.get("due_date") is None,
            task.get("due_date") or "9999-12-31",
            priority_order.get(str(task.get("priority", "medium")).lower(), 3),
            int(task.get("id", 0)),
        )
    )
    filtered_done_tasks = [
        task
        for task in done_tasks
        if not type_filter or task.get("task_type", "study") == type_filter
        if not priority_filter or task.get("priority", "medium") == priority_filter
    ]

    with st.container(border=True, key="task_panel"):
        todo_column, done_column = st.columns(2)
        with todo_column:
            st.subheader(f"To Do · {len(filtered_todo_tasks)}")
            if not filtered_todo_tasks:
                if todo_tasks:
                    st.caption("No open tasks match these filters.")
                else:
                    st.caption("Your open tasks will appear here.")
            for task in filtered_todo_tasks:
                _render_task_card(task, "done")

        with done_column:
            st.subheader(f"Done · {len(filtered_done_tasks)}")
            if not filtered_done_tasks:
                st.caption("Completed tasks will appear here.")
            for task in filtered_done_tasks:
                _render_task_card(task, "todo")


def _render_events() -> None:
    """Display existing calendar events with linked task titles."""

    try:
        events = list_events()
        tasks = list_tasks()
    except Exception as exc:
        logger.exception("Could not load calendar data.")
        st.error(f"Calendar events could not be loaded ({type(exc).__name__}).")
        return

    task_titles = {task["id"]: task["title"] for task in tasks}
    with st.container(border=True, key="schedule_panel"):
        st.subheader(f"Your schedule · {len(events)}")
        if not events:
            st.caption("Scheduled study sessions will appear here.")
            return

        for event in events:
            with st.container(border=True, key=f"event_card_{event['id']}"):
                st.markdown(f"**{event['title']}**")
                st.write(
                    f"{_format_event_time(event['start_time'])} "
                    f"→ {_format_event_time(event['end_time'])}"
                )
                task_id = event.get("task_id")
                if task_id is not None:
                    st.caption(f"Linked task: {task_titles.get(task_id, f'#{task_id}')}")


def _save_daily_plan(preview: dict[str, Any]) -> dict[str, int]:
    """Save the approved plan as linked app events and sync them if connected."""

    session_id = st.session_state.session_id
    plan_date = date.fromisoformat(preview["planning_date"])
    existing_task_ids: set[int] = set()
    for event in list_events():
        task_id = event.get("task_id")
        if task_id is None:
            continue
        try:
            event_start = datetime.fromisoformat(
                str(event["start_time"]).replace("Z", "+00:00")
            ).astimezone()
            if event_start.date() == plan_date:
                existing_task_ids.add(int(task_id))
        except (KeyError, TypeError, ValueError):
            logger.warning("Skipping calendar event with invalid time while saving plan.")

    _write_session_log(
        session_id,
        actor="USER",
        action="daily_plan_approved",
        input_value={
            "planning_date": preview["planning_date"],
            "session_count": len(preview["entries"]),
        },
        output_value={"status": "saving"},
    )

    summary = {
        "created": 0,
        "google_synced": 0,
        "local_only": 0,
        "sync_failed": 0,
        "failed": 0,
        "skipped": 0,
    }
    for entry in preview["entries"]:
        task_id = int(entry["task_id"])
        if task_id in existing_task_ids:
            summary["skipped"] += 1
            continue

        event_input = {
            "title": entry["title"],
            "task_id": task_id,
            "start_time": entry["start"].isoformat(timespec="seconds"),
            "end_time": entry["end"].isoformat(timespec="seconds"),
        }
        try:
            event = create_event(
                title=entry["title"],
                start_time=entry["start"],
                end_time=entry["end"],
                task_id=task_id,
            )
        except Exception as exc:
            logger.exception("Could not save a planned calendar event.")
            summary["failed"] += 1
            _write_session_log(
                session_id,
                actor="TOOL",
                action="create_event",
                input_value=event_input,
                output_value={"status": "error", "error_type": type(exc).__name__},
            )
            continue

        summary["created"] += 1
        existing_task_ids.add(task_id)
        sync_status = event.get("google_calendar_sync", {}).get("status")
        if sync_status in {"synced", "already_synced"}:
            summary["google_synced"] += 1
        elif sync_status == "not_connected":
            summary["local_only"] += 1
        elif sync_status == "failed":
            summary["sync_failed"] += 1

        _write_session_log(
            session_id,
            actor="TOOL",
            action="create_event",
            input_value=event_input,
            output_value={
                "event_id": event["id"],
                "google_calendar_sync": event.get("google_calendar_sync", {}),
            },
        )

    return summary


def _render_daily_planner() -> None:
    """Preview and save a daily schedule built from open tasks and free time."""

    st.markdown("### Build your day plan")
    st.caption(
        "Tasks are ordered by urgency and priority, then placed around busy time "
        "already visible in your app calendar."
    )

    last_result = st.session_state.get("daily_plan_result")
    if last_result:
        if last_result["created"]:
            st.success(
                f"Added {last_result['created']} sessions to your schedule."
            )
        if last_result["google_synced"]:
            st.info(
                f"{last_result['google_synced']} sessions are synced to Google Calendar."
            )
        if last_result["local_only"]:
            st.info(
                f"{last_result['local_only']} sessions are saved in the app only. "
                "Connect Google Calendar in the sidebar to sync them."
            )
        if last_result["sync_failed"]:
            st.warning(
                f"{last_result['sync_failed']} sessions are saved in the app, "
                "but Google Calendar sync needs attention."
            )
        if last_result["failed"]:
            st.error(f"{last_result['failed']} sessions could not be saved.")
        if last_result["skipped"]:
            st.caption(
                f"Skipped {last_result['skipped']} task(s) that already have "
                "a session scheduled for that day."
            )

    with st.form("daily_plan_form", border=True):
        plan_date = st.date_input(
            "Planning date",
            value=datetime.now().astimezone().date(),
            key="daily_plan_date",
        )
        start_column, end_column = st.columns(2)
        with start_column:
            start_time = st.time_input(
                "Start time",
                value=time(9, 0),
                key="daily_plan_start_time",
            )
        with end_column:
            end_time = st.time_input(
                "Finish by",
                value=time(17, 0),
                key="daily_plan_end_time",
            )
        session_column, break_column = st.columns(2)
        with session_column:
            session_minutes = st.number_input(
                "Minutes per task",
                min_value=15,
                max_value=180,
                value=45,
                step=15,
                key="daily_plan_session_minutes",
            )
        with break_column:
            break_minutes = st.number_input(
                "Break between tasks",
                min_value=0,
                max_value=60,
                value=10,
                step=5,
                key="daily_plan_break_minutes",
            )
        submitted = st.form_submit_button(
            "Preview daily plan",
            icon=":material/auto_awesome:",
            width="stretch",
        )

    if submitted:
        if end_time <= start_time:
            st.error("Choose a finish time later than the start time.")
        else:
            try:
                with st.spinner("Checking tasks and calendar availability…"):
                    open_tasks = list_tasks(status="todo")
                    local_events = list_events()
                    events_to_avoid = list(local_events)
                    google_calendar_warning = None
                    google_connected = get_google_calendar_status()["connected"]
                    if google_connected:
                        window_start = datetime.combine(plan_date, start_time).astimezone()
                        window_end = datetime.combine(plan_date, end_time).astimezone()
                        try:
                            events_to_avoid.extend(
                                list_google_calendar_events(window_start, window_end)
                            )
                        except Exception as exc:
                            logger.exception(
                                "Could not read Google Calendar availability."
                            )
                            google_calendar_warning = (
                                "Google Calendar availability could not be read "
                                f"({type(exc).__name__}). This preview uses only "
                                "events saved in the app."
                            )

                    entries, unscheduled_count, already_scheduled_count = (
                        _build_daily_plan(
                            tasks=open_tasks,
                            events=events_to_avoid,
                            planning_date=plan_date,
                            start_time=start_time,
                            end_time=end_time,
                            session_minutes=int(session_minutes),
                            break_minutes=int(break_minutes),
                        )
                    )
                st.session_state["daily_plan_result"] = None
                st.session_state["daily_plan_preview"] = {
                    "planning_date": plan_date.isoformat(),
                    "start_time": start_time.isoformat(timespec="minutes"),
                    "end_time": end_time.isoformat(timespec="minutes"),
                    "session_minutes": int(session_minutes),
                    "break_minutes": int(break_minutes),
                    "entries": entries,
                    "unscheduled_count": unscheduled_count,
                    "already_scheduled_count": already_scheduled_count,
                    "google_calendar_warning": google_calendar_warning,
                }
            except Exception as exc:
                logger.exception("Could not build the daily plan.")
                st.error(f"The daily plan could not be built ({type(exc).__name__}).")

    preview = st.session_state.get("daily_plan_preview")
    if not preview:
        return

    plan_date = date.fromisoformat(preview["planning_date"])
    with st.container(border=True, key="daily_plan_preview_panel"):
        st.markdown(f"#### Preview · {plan_date.strftime('%A, %B %d')}")
        st.caption(
            f"{preview['start_time']}–{preview['end_time']} · "
            f"{preview['session_minutes']}-minute task blocks · "
            f"{preview['break_minutes']}-minute breaks"
        )
        if preview["google_calendar_warning"]:
            st.warning(preview["google_calendar_warning"])
        if preview["already_scheduled_count"]:
            st.info(
                f"Skipped {preview['already_scheduled_count']} task(s) that already "
                "have a session scheduled for that date."
            )
        if preview["unscheduled_count"]:
            st.warning(
                f"{preview['unscheduled_count']} open task(s) did not fit in this "
                "time window. Extend the day or shorten the task blocks to fit more."
            )
        if not preview["entries"]:
            st.caption(
                "No sessions fit this day. Add open tasks or choose a larger time window."
            )
            return

        for index, entry in enumerate(preview["entries"], start=1):
            with st.container(border=True, key=f"daily_plan_item_{index}"):
                start_label = entry["start"].astimezone().strftime("%I:%M %p")
                end_label = entry["end"].astimezone().strftime("%I:%M %p")
                st.markdown(
                    f"**{start_label}–{end_label} · {entry['task_title']}**"
                )
                st.caption(f"{entry['task_type']} · {entry['reason']}")

        st.caption(
            "Saving adds linked sessions to the app schedule and syncs them to "
            "Google Calendar when connected."
        )
        if st.button(
            f"Add {len(preview['entries'])} sessions to calendar",
            key="save_daily_plan_button",
            icon=":material/event_available:",
            width="stretch",
        ):
            with st.spinner("Adding sessions to your schedule…"):
                try:
                    result = _save_daily_plan(preview)
                except Exception as exc:
                    logger.exception("Could not save the approved daily plan.")
                    st.error(f"The plan could not be saved ({type(exc).__name__}).")
                else:
                    st.session_state["daily_plan_result"] = result
                    st.session_state["daily_plan_preview"] = None
                    st.rerun()


def _render_google_calendar_controls() -> None:
    """Render opt-in connection and sync controls in the sidebar."""

    status = get_google_calendar_status()
    st.markdown("### :material/sync: Google Calendar")

    if not status["client_secrets_configured"]:
        st.badge("Not connected", icon=":material/link_off:", color="orange")
        st.warning(
            "Google OAuth credentials are missing. Save the downloaded Desktop "
            "OAuth JSON as data/google_oauth_client.json, then restart the app."
        )
        st.caption("See README.md for the Google Cloud setup steps.")
        return

    if status["connected"]:
        st.badge("Connected", icon=":material/check:", color="green")
        st.caption(
            "New events get a 10-minute popup reminder. Sync existing events to add it there too."
        )
        if st.button(
            "Sync events & reminders",
            key="sync_google_calendar_button",
            icon=":material/cloud_sync:",
            width="stretch",
        ):
            try:
                with st.spinner("Syncing app events to Google Calendar…"):
                    result = sync_all_local_events()
                if result["failed"]:
                    st.warning(
                        f"Synced {result['synced']} new events and configured "
                        f"{result['reminders_set']} reminders; "
                        f"{result['failed']} events need attention. "
                        "Reconnect Google Calendar or retry."
                    )
                else:
                    st.success(
                        f"Google Calendar updated: {result['synced']} events added, "
                        f"{result['already_synced']} already synced, and "
                        f"{result['reminders_set']} 10-minute reminders set."
                    )
            except Exception as exc:
                logger.exception("Google Calendar bulk sync failed.")
                st.error(f"Google Calendar sync failed ({type(exc).__name__}).")

        if st.button(
            "Disconnect on this device",
            key="disconnect_google_calendar_button",
            width="stretch",
        ):
            disconnect_google_calendar()
            st.toast("Google Calendar disconnected on this device")
            st.rerun()
        return

    st.badge("Not connected", icon=":material/link_off:", color="orange")
    if st.button(
        "Connect Google Calendar",
        key="connect_google_calendar_button",
        icon=":material/event_available:",
        width="stretch",
    ):
        try:
            with st.spinner("Waiting for Google authorization…"):
                connect_google_calendar()
            st.toast("Google Calendar connected", icon=":material/check_circle:")
            st.rerun()
        except Exception as exc:
            logger.exception("Could not connect Google Calendar.")
            st.error(f"Google Calendar connection failed: {exc}")


def _render_execution_log(session_id: str) -> None:
    """Show current-session USER, AGENT, TOOL, and LOG events."""

    try:
        rows = list_logs(session_id)
    except Exception as exc:
        logger.exception("Could not load the current execution log.")
        st.error(f"Execution log could not be loaded ({type(exc).__name__}).")
        return

    st.caption(f"Session {session_id[:8]}… · {len(rows)} events")
    if not rows:
        st.caption("Your execution history will appear here after a chat request.")
        return

    actor_icons = {
        "USER": ":material/person:",
        "AGENT": ":material/auto_awesome:",
        "TOOL": ":material/build:",
        "LOG": ":material/database:",
    }
    for row in rows:
        icon = actor_icons.get(row["actor"], ":material/circle:")
        with st.container(border=True, key=f"execution_log_card_{row['id']}"):
            st.markdown(f"{icon} **{row['actor']} · {row['action']}**")
            st.caption(f"Step {row['step_no']} · {row['timestamp']}")
            with st.expander("Input and output", key=f"log_details_{row['id']}"):
                st.markdown("**Input**")
                _render_log_value(row["input"])
                st.markdown("**Output**")
                _render_log_value(row["output"])


def _is_simple_greeting(message: str) -> bool:
    """Recognize a standalone greeting so it gets a friendly, direct reply."""

    words = message.casefold().split()
    normalized = " ".join(
        cleaned
        for word in words
        if (cleaned := "".join(char for char in word if char.isalnum()))
    )
    return normalized in {
        "hi",
        "hii",
        "hiii",
        "hello",
        "helloo",
        "hey",
        "heyy",
        "yo",
        "hi there",
        "hello there",
        "hey there",
        "good morning",
        "good afternoon",
        "good evening",
    }


def _should_use_selected_pdf(message: str) -> bool:
    """Use the selected PDF only for document-related requests."""

    text = message.casefold().strip()
    completion_phrases = (
        "i completed",
        "i've completed",
        "i have completed",
        "i finished",
        "i've finished",
        "i have finished",
        "done with",
        "mark as done",
        "mark complete",
        "mark it done",
    )
    if any(phrase in text for phrase in completion_phrases):
        return False

    explicit_document_terms = (
        "pdf",
        "document",
        "syllabus",
        "uploaded file",
        "selected file",
        "this file",
        "attached file",
    )
    if any(term in text for term in explicit_document_terms):
        return True

    document_actions = (
        "summarize",
        "summary",
        "extract",
        "main topics",
        "key topics",
        "list the topics",
        "study plan",
        "learning plan",
        "what does it say",
        "what is in it",
        "what's in it",
        "content of",
    )
    if any(action in text for action in document_actions):
        return True

    starts_with_question = text.startswith(("what ", "explain ", "list ", "tell me "))
    asks_about_course_section = any(
        term in text for term in ("chapter", "module", "topic", "exam")
    )
    return starts_with_question and asks_about_course_section


def _handle_chat_message(
    user_message: str,
    attached_image_path: str | None = None,
    attached_image_name: str | None = None,
    attached_document_path: str | None = None,
    attached_document_name: str | None = None,
) -> None:
    """Log a user turn, invoke the existing agent helper, and save its reply."""

    session_id = st.session_state.session_id
    selected_pdf = st.session_state.get("active_pdf_path")
    agent_message = user_message
    if (
        selected_pdf
        and not attached_document_path
        and _should_use_selected_pdf(user_message)
    ):
        agent_message = (
            f"{user_message}\n\n"
            f"The PDF selected in the app is `{selected_pdf}`. "
            "If the user's request refers to the uploaded or selected PDF, "
            "use retrieve_document with this exact file_path and the user's "
            "question. Set overview=true for a summary or broad overview. Do "
            "not ask the user to upload it again."
        )
    if attached_image_path:
        agent_message += (
            f"\n\nThe user attached an image named `{attached_image_name}` at "
            f"`{attached_image_path}`. Use analyze_image with this exact "
            "file_path to inspect it. Follow the user's question about the image."
        )
    if attached_document_path:
        agent_message += (
            f"\n\nThe user attached a document named `{attached_document_name}` at "
            f"`{attached_document_path}`. Use retrieve_document with this exact "
            "file_path and the user's question. Set overview=true for a summary "
            "or broad overview. Ground the answer in retrieved passages."
        )

    user_entry = {"role": "user", "content": user_message}
    if attached_image_path:
        user_entry["image_path"] = attached_image_path
        user_entry["image_name"] = attached_image_name or "Attached image"
    if attached_document_path:
        user_entry["document_path"] = attached_document_path
        user_entry["document_name"] = attached_document_name or "Attached document"
    st.session_state.chat_history.append(user_entry)
    _write_session_log(
        session_id,
        actor="USER",
        action="chat_message",
        input_value={
            "text": user_message,
            "image": attached_image_name,
            "document": attached_document_name,
        },
        output_value={
            "status": "submitted",
            "selected_pdf": selected_pdf,
            "image_attached": bool(attached_image_path),
            "document_attached": bool(attached_document_path),
        },
    )
    with st.chat_message("user", avatar=str(USER_AVATAR_PATH)):
        st.markdown(user_message)
        if attached_image_path:
            st.image(
                str(PROJECT_ROOT / attached_image_path),
                caption=attached_image_name,
                width="stretch",
                alt=f"Preview of uploaded image {attached_image_name or ''}".strip(),
            )
        if attached_document_path:
            st.caption(f"Attached document: {attached_document_name}")

    if (
        _is_simple_greeting(user_message)
        and not attached_image_path
        and not attached_document_path
    ):
        answer = (
            "Hi! 👋 Good to see you. I can help with your documents, tasks, and "
            "study schedule. Just tell me what you need."
        )
        _write_session_log(
            session_id,
            actor="AGENT",
            action="greeting_response",
            input_value={"request": user_message},
            output_value={"text": answer},
        )
        with st.chat_message("assistant", avatar=str(ROBOT_AVATAR_PATH)):
            st.markdown(answer)
        st.session_state.chat_history.append(
            {"role": "assistant", "content": answer}
        )
        st.rerun()

    _write_session_log(
        session_id,
        actor="AGENT",
        action="planning_started",
        input_value={"request": user_message},
        output_value={"status": "running"},
    )

    conversation_history = [
        {"role": entry["role"], "content": entry["content"]}
        for entry in st.session_state.chat_history[-12:]
        if entry.get("role") in {"user", "assistant"}
        and isinstance(entry.get("content"), str)
        and entry["content"].strip()
    ]
    if conversation_history and conversation_history[-1]["role"] == "user":
        # The current message may include selected-file context for the agent.
        conversation_history[-1]["content"] = agent_message
    else:
        conversation_history.append({"role": "user", "content": agent_message})

    try:
        previous_log_ids = {row["id"] for row in list_logs(session_id)}
    except Exception:
        logger.exception("Could not snapshot prior tool log IDs.")
        previous_log_ids = set()

    try:
        with st.chat_message("assistant", avatar=str(ROBOT_AVATAR_PATH)):
            with st.spinner("The assistant is working…"):
                with st.status("Planning your request…", expanded=True) as status:
                    try:
                        status.update(
                            label="Running the assistant and its tools…",
                            state="running",
                        )
                        result, _ = invoke_agent_with_logging(
                            _get_agent(build_system_prompt()),
                            agent_message,
                            session_id=session_id,
                            conversation_history=conversation_history,
                        )
                        answer = _assistant_text(result)
                        status.update(label="Response ready", state="complete")
                    except Exception:
                        status.update(label="Request could not be completed", state="error")
                        raise
            st.markdown(answer)

        _toast_successful_creations(session_id, previous_log_ids)
        _write_session_log(
            session_id,
            actor="AGENT",
            action="assistant_response",
            input_value={"request": user_message},
            output_value={"text": answer},
        )
    except Exception as exc:
        logger.exception("The assistant could not complete a chat turn.")
        answer = _friendly_agent_error(exc)
        _write_session_log(
            session_id,
            actor="AGENT",
            action="assistant_error",
            input_value={"request": user_message},
            output_value={"error_type": type(exc).__name__},
        )
        with st.chat_message("assistant", avatar=str(ROBOT_AVATAR_PATH)):
            st.error(answer)

    st.session_state.chat_history.append({"role": "assistant", "content": answer})
    st.rerun()


def main() -> None:
    """Render the polished chatbot, task view, and schedule view."""

    try:
        initialize_database()
    except Exception as exc:
        logger.exception("Could not initialize the application database.")
        st.error(f"The local database could not be opened ({type(exc).__name__}).")
        st.stop()

    st.session_state.setdefault("session_id", uuid4().hex)
    st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("intro_seen", False)
    _apply_custom_css(st.session_state.chat_history)
    suggested_prompt: str | None = None

    # Sidebar section: workspace and session controls.
    with st.sidebar:
        st.markdown("### :material/workspaces: Workspace")
        if st.button(
            "New chat",
            key="new_chat_button",
            icon=":material/add_comment:",
            width="stretch",
        ):
            st.session_state.session_id = uuid4().hex
            st.session_state.chat_history = []
            st.session_state.intro_seen = False
            st.rerun()

        # After the conversation starts, keep quick prompts in the Workspace.
        if st.session_state.chat_history:
            st.markdown("**Quick prompts**")
            for suggestion in SUGGESTIONS[:3]:
                if st.button(
                    suggestion["title"],
                    key=f"workspace_suggestion_button_{suggestion['key']}",
                    icon=suggestion["icon"],
                    width="stretch",
                ):
                    suggested_prompt = suggestion["prompt"]

        # Sidebar section: PDF upload, selection, and file inventory.
        st.markdown("### :material/folder_open: Documents")
        uploaded_file = st.file_uploader(
            "Upload a PDF",
            type=["pdf"],
            key="pdf_upload",
            help="The assistant can read the selected PDF when you ask about it.",
        )
        if uploaded_file is not None:
            try:
                saved_path = _save_pdf_upload(uploaded_file)
                selected_path = f"data/{saved_path.name}"
                upload_signature = hashlib.sha256(
                    uploaded_file.getvalue()
                ).hexdigest()
                upload_signature = f"{saved_path.name}:{upload_signature}"
                if (
                    st.session_state.get("last_uploaded_pdf_signature")
                    != upload_signature
                ):
                    # Select a newly uploaded file before creating the widget.
                    st.session_state["active_pdf_selector"] = selected_path
                    st.session_state["last_uploaded_pdf_signature"] = upload_signature
                    st.toast("PDF added to your workspace", icon=":material/upload_file:")
            except Exception as exc:
                st.error(f"The PDF could not be saved ({type(exc).__name__}).")

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        pdf_paths = sorted(
            DATA_DIR.glob("*.pdf"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        pdf_choices = [f"data/{path.name}" for path in pdf_paths]
        if pdf_choices:
            if st.session_state.get("active_pdf_selector") not in pdf_choices:
                st.session_state["active_pdf_selector"] = pdf_choices[0]
            selected_pdf = st.selectbox(
                "PDF to use in chat",
                options=pdf_choices,
                key="active_pdf_selector",
            )
            st.session_state["active_pdf_path"] = selected_pdf
            selected_name = Path(selected_pdf).name
            selected_file = DATA_DIR / selected_name
            with st.container(border=True, key="active_pdf_card"):
                st.markdown(f"**:material/description: {selected_name}**")
                st.badge("Active", icon=":material/check:", color="green")
                st.caption(_format_file_size(selected_file.stat().st_size))

            st.markdown("**PDFs in data/**")
            for index, pdf_path in enumerate(pdf_paths):
                with st.container(border=True, key=f"pdf_inventory_card_{index}"):
                    st.markdown(f"**{pdf_path.name}**")
                    st.caption(_format_file_size(pdf_path.stat().st_size))
        else:
            st.session_state["active_pdf_path"] = None
            st.caption("Upload a PDF to make it available here.")

        st.caption(
            "When you ask the assistant to analyze a PDF, extracted text is sent "
            "to the configured model and saved in the local execution log."
        )

        # Sidebar section: optional external Google Calendar connection.
        _render_google_calendar_controls()

        # Sidebar section: session ID and execution history.
        st.markdown("### :material/history: Session")
        session_id = st.session_state.session_id
        st.caption(f"Current session · `{session_id[:8]}…`")
        with st.expander(
            "Copy full session ID",
            icon=":material/content_copy:",
            key="session_id_expander",
        ):
            st.code(session_id, language=None)
        with st.expander(
            "Execution log",
            icon=":material/list_alt:",
            key="execution_log_expander",
            on_change="rerun",
        ) as log_panel:
            if log_panel.open:
                _render_execution_log(session_id)

    # Main page section: branded title and the three requested views.
    with st.container(key="app_hero"):
        st.markdown(
            """
            <div class="robot-brand-lockup">
              <div class="robot-brand-mark" role="img" aria-label="Robot assistant">
                <svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
                  <path d="M32 8V15" stroke="white" stroke-width="4" stroke-linecap="round"/>
                  <circle cx="32" cy="7" r="3" fill="#E6E3FF"/>
                  <rect x="12" y="17" width="40" height="33" rx="11" fill="white"/>
                  <rect x="17" y="23" width="30" height="19" rx="7" fill="#43269F"/>
                  <circle cx="25" cy="32.5" r="3" fill="white"/>
                  <circle cx="39" cy="32.5" r="3" fill="white"/>
                  <path d="M25 47H39" stroke="#E6E3FF" stroke-width="3" stroke-linecap="round"/>
                  <path d="M7 28V39M57 28V39" stroke="white" stroke-width="4" stroke-linecap="round"/>
                </svg>
              </div>
              <div class="robot-brand-copy">
                <p class="brand-eyebrow">YOUR PERSONAL STUDY WORKSPACE</p>
                <h1>Agentic AI Task Assistant</h1>
                <p class="brand-description">Read documents, organize tasks, and plan your study time in chat.</p>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    chat_tab, tasks_tab, schedule_tab, daily_plan_tab = st.tabs(
        ["Chat", "Tasks", "Schedule", "Daily plan"]
    )

    # Chat section: welcome suggestions, history, and message input.
    with chat_tab:
        if not st.session_state.chat_history:
            should_animate_intro = not st.session_state.intro_seen
            st.session_state.intro_seen = True
            with st.container(key="welcome_panel"):
                components.html(
                    _welcome_intro_html(animate=should_animate_intro),
                    height=250,
                    scrolling=False,
                )

                st.markdown("##### Try one of these:")
                suggestion_columns = st.columns(3, gap="small")
                for column, suggestion in zip(
                    suggestion_columns,
                    SUGGESTIONS[:3],
                ):
                    with column:
                        if st.button(
                            suggestion["title"],
                            key=f"intro_suggestion_button_{suggestion['key']}",
                            icon=suggestion["icon"],
                            width="stretch",
                        ):
                            suggested_prompt = suggestion["prompt"]

        with st.container(key="chat_history_panel"):
            for index, message in enumerate(st.session_state.chat_history):
                role = "user" if message["role"] == "user" else "assistant"
                avatar = (
                    str(USER_AVATAR_PATH)
                    if role == "user"
                    else str(ROBOT_AVATAR_PATH)
                )
                with st.chat_message(role, avatar=avatar):
                    with st.container(key=f"chat_bubble_{role}_{index}"):
                        st.markdown(message["content"])
                        if message.get("image_path"):
                            st.image(
                                str(PROJECT_ROOT / message["image_path"]),
                                caption=message.get("image_name", "Attached image"),
                                width="stretch",
                                alt=(
                                    "Preview of uploaded image "
                                    f"{message.get('image_name', '')}"
                                ).strip(),
                            )
                        if message.get("document_path"):
                            st.caption(
                                "Attached document: "
                                f"{message.get('document_name', 'document')}"
                            )

        st.caption(
            "Use the microphone to speak. If its button shows !, open the site settings "
            "beside this page's address, set Microphone to Allow, then reload. You can "
            "also attach a WAV, MP3, M4A, MP4, MPEG, MPGA, or WEBM recording."
        )
        prompt = st.chat_input(
            "Message, record a voice note, or attach a file…",
            key="chat_input",
            accept_file=True,
            file_type=[
                "png",
                "jpg",
                "jpeg",
                "webp",
                *(suffix.lstrip(".") for suffix in SUPPORTED_DOCUMENT_EXTENSIONS),
                "wav",
                "mp3",
                "m4a",
                "mp4",
                "mpeg",
                "mpga",
                "webm",
            ],
            accept_audio=True,
            submit_mode="disable",
        )
        if suggested_prompt:
            _handle_chat_message(suggested_prompt)
        elif prompt:
            if isinstance(prompt, str):
                prompt_text = prompt.strip()
                audio_recording = None
                uploaded_files = []
            else:
                prompt_text = (prompt.text or "").strip()
                audio_recording = prompt.audio
                uploaded_files = prompt.files

            attached_image_path = None
            attached_image_name = None
            attached_document_path = None
            attached_document_name = None
            attachment_failed = False
            if uploaded_files:
                uploaded_file = uploaded_files[0]
                suffix = Path(str(uploaded_file.name)).suffix.lower()
                try:
                    if suffix in SUPPORTED_IMAGE_MIME_TYPES:
                        attached_image_path, attached_image_name = _save_image_upload(
                            uploaded_file
                        )
                    elif suffix in SUPPORTED_DOCUMENT_EXTENSIONS:
                        (
                            attached_document_path,
                            attached_document_name,
                        ) = _save_document_upload(uploaded_file)
                    elif suffix in {
                        ".wav",
                        ".mp3",
                        ".m4a",
                        ".mp4",
                        ".mpeg",
                        ".mpga",
                        ".webm",
                    }:
                        audio_recording = uploaded_file
                    else:
                        raise ValueError(
                            "Choose a supported document, image, or audio file."
                        )
                except (OSError, ValueError) as exc:
                    logger.exception("Could not save the attached file.")
                    st.error(f"I couldn't use that file: {exc}")
                    attachment_failed = True

            if audio_recording is not None:
                try:
                    with st.spinner("Transcribing your voice…"):
                        transcript = _transcribe_voice_message(audio_recording)
                except Exception as exc:
                    logger.exception("Could not transcribe a voice message.")
                    st.error(
                        "I couldn't transcribe that recording. Check the OpenAI API "
                        "key and audio format. If live recording did not start, allow "
                        "Microphone for this site in your browser and reload. "
                        f"(Error: {type(exc).__name__})"
                    )
                else:
                    if transcript:
                        prompt_text = "\n\n".join(
                            part for part in (prompt_text, transcript) if part
                        )
                    elif not prompt_text:
                        st.warning("I couldn't hear clear speech. Please try again.")

            if attached_image_path and not prompt_text:
                prompt_text = "Describe this image and any readable text."
            elif attached_document_path and not prompt_text:
                prompt_text = "Summarize this document and identify its main points."

            if prompt_text and not attachment_failed:
                _handle_chat_message(
                    prompt_text,
                    attached_image_path=attached_image_path,
                    attached_image_name=attached_image_name,
                    attached_document_path=attached_document_path,
                    attached_document_name=attached_document_name,
                )

    # Tasks section: existing database tasks with a clean empty state.
    with tasks_tab:
        _render_personalized_recommendations()
        st.subheader("Your tasks", icon=":material/checklist:")
        _render_tasks()

    # Schedule section: existing calendar entries with a clean empty state.
    with schedule_tab:
        st.subheader("Study schedule", icon=":material/calendar_month:")
        _render_events()

    # Daily planning section: preview time blocks, then explicitly save them.
    with daily_plan_tab:
        st.subheader("Plan your day", icon=":material/auto_awesome:")
        _render_daily_planner()


if __name__ == "__main__":
    main()
