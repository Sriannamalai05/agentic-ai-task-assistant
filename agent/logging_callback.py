"""Persist LangChain tool calls in the project's SQLite execution log."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import Runnable

from db.database import add_log, list_logs

logger = logging.getLogger(__name__)


def _utc_timestamp(value: datetime) -> str:
    """Format a datetime as an ISO 8601 UTC timestamp."""

    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _tool_output_is_error(output: Any) -> bool:
    """Recognize the JSON error envelope returned by the wrapped tools."""

    if not isinstance(output, str):
        return False
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError:
        return False
    return isinstance(parsed, dict) and parsed.get("ok") is False


@dataclass
class _PendingToolCall:
    """Input and start time held between a tool's start and finish callbacks."""

    name: str
    input_value: object
    started_at: datetime
    started_clock: float


class SQLiteToolCallLoggingCallbackHandler(BaseCallbackHandler):
    """Write each LangChain tool call to SQLite when the tool finishes.

    Create one handler per user turn and pass it to ``agent.invoke`` through
    ``config={"callbacks": [handler]}``. Reuse the same session ID across turns
    to group their tool logs together.
    """

    # Keep the synchronous SQLite write inside the invocation so its log rows
    # are available as soon as ``agent.invoke`` returns.
    run_inline = True
    raise_error = False

    def __init__(
        self,
        session_id: str | None = None,
        db_path: str | Path | None = None,
    ) -> None:
        if session_id is not None and (
            not isinstance(session_id, str) or not session_id.strip()
        ):
            raise ValueError("session_id must be non-empty text when provided.")

        self.session_id = session_id.strip() if session_id else uuid4().hex
        self.db_path = db_path
        self._lock = threading.RLock()
        self._pending: dict[str, _PendingToolCall] = {}

        # Continue numbering when the same session is used for another turn.
        try:
            previous_logs = list_logs(self.session_id, db_path=self.db_path)
            self._next_step_no = max(
                (int(row["step_no"]) for row in previous_logs), default=0
            ) + 1
        except Exception:
            # Logging setup should not prevent a user request from running.
            logger.exception(
                "Could not read existing tool-log steps for session %s.",
                self.session_id,
            )
            self._next_step_no = 1

    def on_tool_start(
        self,
        serialized: dict[str, Any] | None,
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        inputs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Remember the tool name, arguments, and start time."""

        name = (
            kwargs.get("name")
            or (serialized or {}).get("name")
            or "unknown_tool"
        )
        pending = _PendingToolCall(
            name=str(name),
            input_value=inputs if inputs is not None else input_str,
            started_at=datetime.now(timezone.utc),
            started_clock=time.perf_counter(),
        )
        with self._lock:
            self._pending[str(run_id)] = pending

    def on_tool_end(
        self,
        output: Any,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Persist successful results and wrapped-tool error results."""

        status = "error" if _tool_output_is_error(output) else "success"
        self._finish_tool_call(run_id=run_id, output=output, status=status)

    def on_tool_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,
    ) -> None:
        """Persist tools that raise instead of returning a result."""

        self._finish_tool_call(
            run_id=run_id,
            output={"error_type": type(error).__name__, "error": str(error)},
            status="error",
        )

    def _finish_tool_call(
        self,
        run_id: UUID,
        output: Any,
        status: str,
    ) -> None:
        """Write a completed tool call, including duration and result status."""

        finished_at = datetime.now(timezone.utc)
        with self._lock:
            pending = self._pending.pop(str(run_id), None)
            step_no = self._next_step_no
            self._next_step_no += 1

        if pending is None:
            # Defensive fallback in case a callback implementation reports an
            # end/error without a matching start event.
            pending = _PendingToolCall(
                name="unknown_tool",
                input_value="",
                started_at=finished_at,
                started_clock=time.perf_counter(),
            )

        duration_ms = round((time.perf_counter() - pending.started_clock) * 1000, 2)
        output_value = {
            "status": status,
            "result": output,
            "started_at": _utc_timestamp(pending.started_at),
            "finished_at": _utc_timestamp(finished_at),
            "duration_ms": duration_ms,
        }

        try:
            tool_log = add_log(
                session_id=self.session_id,
                step_no=step_no,
                actor="TOOL",
                action=pending.name,
                input_value=pending.input_value,
                output_value=output_value,
                db_path=self.db_path,
            )
        except Exception:
            # The assistant should remain usable even if SQLite logging fails.
            logger.exception(
                "Could not save tool call %s to the execution log.", pending.name
            )
            return

        # Add an explicit audit entry so the UI can show that the tool result
        # was persisted successfully after the TOOL event.
        with self._lock:
            log_step_no = self._next_step_no
            self._next_step_no += 1
        try:
            add_log(
                session_id=self.session_id,
                step_no=log_step_no,
                actor="LOG",
                action="tool_call_persisted",
                input_value={"tool": pending.name, "tool_log_id": tool_log["id"]},
                output_value={"stored": True, "timestamp": tool_log["timestamp"]},
                db_path=self.db_path,
            )
        except Exception:
            logger.exception(
                "Could not save the log confirmation for tool call %s.", pending.name
            )


def invoke_agent_with_logging(
    agent: Runnable,
    user_message: str,
    session_id: str | None = None,
    db_path: str | Path | None = None,
    conversation_history: list[dict[str, str]] | None = None,
) -> tuple[Any, str]:
    """Invoke an agent with recent chat context and persist its tool calls."""

    if not isinstance(user_message, str) or not user_message.strip():
        raise ValueError("user_message must be non-empty text.")

    callback = SQLiteToolCallLoggingCallbackHandler(
        session_id=session_id,
        db_path=db_path,
    )
    messages = [
        {"role": "user", "content": user_message.strip()}
    ]
    if conversation_history:
        messages = [
            {"role": message["role"], "content": message["content"]}
            for message in conversation_history
            if message.get("role") in {"user", "assistant"}
            and isinstance(message.get("content"), str)
            and message["content"].strip()
        ]
        if messages and messages[-1]["role"] == "user":
            # Keep the latest turn's app-injected file context as well.
            messages[-1]["content"] = user_message.strip()
        else:
            messages.append({"role": "user", "content": user_message.strip()})

    result = agent.invoke(
        {"messages": messages},
        config={"callbacks": [callback]},
    )
    return result, callback.session_id
