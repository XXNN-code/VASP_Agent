"""Backend-neutral message types.

The runtime used to speak only the ``claude-agent-sdk`` message dialect: every
consumer (CLI printer, web history, event log, scheduler) did ``isinstance(msg,
AssistantMessage)`` against classes imported from the SDK. That made the whole
project unusable without Claude Code installed, even if a different agent
backend was doing the work.

This module defines the same shapes locally. A backend converts whatever its
agent emits into these classes, and everything downstream stays unchanged.
When ``claude-agent-sdk`` happens to be installed its messages are converted on
the way in (see :func:`from_sdk`), so only one set of types is ever circulated.
"""

from __future__ import annotations

import dataclasses
from typing import Any, Optional

__all__ = [
    "TextBlock",
    "ThinkingBlock",
    "ToolUseBlock",
    "ToolResultBlock",
    "AssistantMessage",
    "UserMessage",
    "SystemMessage",
    "ResultMessage",
    "StreamEvent",
    "ProcessError",
    "from_sdk",
]


@dataclasses.dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclasses.dataclass
class ThinkingBlock:
    thinking: str
    signature: str = ""
    type: str = "thinking"


@dataclasses.dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclasses.dataclass
class ToolResultBlock:
    tool_use_id: str
    content: Any = ""
    is_error: Optional[bool] = None
    type: str = "tool_result"


@dataclasses.dataclass
class AssistantMessage:
    content: list[Any]
    model: Optional[str] = None


@dataclasses.dataclass
class UserMessage:
    content: Any


@dataclasses.dataclass
class SystemMessage:
    subtype: str
    data: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class ResultMessage:
    subtype: str = "success"
    duration_ms: int = 0
    duration_api_ms: int = 0
    is_error: bool = False
    num_turns: int = 0
    session_id: str = ""
    total_cost_usd: Optional[float] = None
    usage: Any = None
    result: Optional[str] = None
    stop_reason: Optional[str] = None
    model_usage: Any = None
    permission_denials: Any = None
    api_error_status: Any = None


@dataclasses.dataclass
class StreamEvent:
    uuid: str
    session_id: str
    event: dict[str, Any]


class ProcessError(Exception):
    """Raised when an agent process/backend fails.

    Kept under the SDK's name because the CLI already catches and pattern-matches
    on it. When the SDK is installed the SDK class is aliased to this one below,
    so both backends raise something the existing handlers understand.
    """


try:  # pragma: no cover - depends on the optional Claude Code installation
    from claude_agent_sdk import ProcessError as _SDKProcessError  # type: ignore

    ProcessError = _SDKProcessError  # type: ignore[misc,assignment]
except Exception:  # pragma: no cover
    _SDKProcessError = None


_CANONICAL = (
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
    ToolResultBlock,
    AssistantMessage,
    UserMessage,
    SystemMessage,
    ResultMessage,
    StreamEvent,
)


def _blocks(value: Any) -> list[Any]:
    items = value if isinstance(value, list) else []
    return [from_sdk(item) for item in items]


def from_sdk(msg: Any) -> Any:
    """Convert an SDK message (or any duck-typed object) into a canonical one.

    Unknown objects are returned untouched: some SDK versions emit extra message
    families the UI merely logs, and dropping them would lose trajectory data.
    """
    if msg is None or isinstance(msg, _CANONICAL):
        return msg
    if isinstance(msg, dict):
        return msg

    name = type(msg).__name__
    if name == "TextBlock":
        return TextBlock(text=getattr(msg, "text", ""))
    if name == "ThinkingBlock":
        return ThinkingBlock(
            thinking=getattr(msg, "thinking", ""),
            signature=getattr(msg, "signature", "") or "",
        )
    if name == "ToolUseBlock":
        raw = getattr(msg, "input", None)
        return ToolUseBlock(
            id=getattr(msg, "id", ""),
            name=getattr(msg, "name", ""),
            input=raw if isinstance(raw, dict) else {"value": raw},
        )
    if name == "ToolResultBlock":
        return ToolResultBlock(
            tool_use_id=getattr(msg, "tool_use_id", ""),
            content=getattr(msg, "content", ""),
            is_error=getattr(msg, "is_error", None),
        )
    if name == "AssistantMessage":
        return AssistantMessage(
            content=_blocks(getattr(msg, "content", [])),
            model=getattr(msg, "model", None),
        )
    if name == "UserMessage":
        return UserMessage(content=_blocks(getattr(msg, "content", None)) or getattr(msg, "content", None))
    if name == "SystemMessage":
        data = getattr(msg, "data", None)
        return SystemMessage(
            subtype=getattr(msg, "subtype", "") or "",
            data=data if isinstance(data, dict) else {},
        )
    if name == "ResultMessage":
        return ResultMessage(
            subtype=getattr(msg, "subtype", "") or "",
            duration_ms=getattr(msg, "duration_ms", 0) or 0,
            duration_api_ms=getattr(msg, "duration_api_ms", 0) or 0,
            is_error=bool(getattr(msg, "is_error", False)),
            num_turns=getattr(msg, "num_turns", 0) or 0,
            session_id=getattr(msg, "session_id", "") or "",
            total_cost_usd=getattr(msg, "total_cost_usd", None),
            usage=getattr(msg, "usage", None),
            result=getattr(msg, "result", None),
            stop_reason=getattr(msg, "stop_reason", None),
            model_usage=getattr(msg, "model_usage", None),
            permission_denials=getattr(msg, "permission_denials", None),
            api_error_status=getattr(msg, "api_error_status", None),
        )
    if name == "StreamEvent":
        event = getattr(msg, "event", None)
        return StreamEvent(
            uuid=getattr(msg, "uuid", "") or "",
            session_id=getattr(msg, "session_id", "") or "",
            event=event if isinstance(event, dict) else {},
        )
    return msg
