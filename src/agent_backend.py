"""Pluggable agent backends.

The runtime originally spoke to exactly one agent: Claude Code, through
``claude-agent-sdk``. Everything else in the project (system prompt, skills,
scheduler, event log) was already agent-neutral, so the coupling lived in a
handful of ``ClaudeSDKClient(...)`` constructions.

This module turns that into a registry:

``claude``
    Claude Code CLI via ``claude-agent-sdk`` — the previous behaviour, unchanged.

``openai``
    A self-contained tool-calling agent loop on any OpenAI-compatible endpoint
    (OpenAI, DeepSeek, Qwen, Kimi, vLLM, Ollama, ...). It implements the same
    Bash/Read/Write/Edit/Glob/Grep/Skill surface Claude Code provides, plus the
    project's MCP tools (``setup_vasp_inputs``, literature search).

``command``
    Any external agent CLI, driven by a command template. The agent owns its own
    tools; the runtime only streams its output and records the result.

Pick one with ``--agent-backend`` or ``VASP_AGENT_BACKEND``. All three expose the
same small client interface (``connect/query/receive_messages/receive_response/
interrupt/disconnect``) and emit the canonical messages from
:mod:`src.agent_messages`.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import shlex
import sys
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Optional, Union, get_args, get_origin

from .agent_messages import (
    AssistantMessage,
    ProcessError,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
    from_sdk,
)
from .agent_tools import BUILTIN_TOOLS, ToolContext, run_builtin, terminate_background

CLAUDE_STDERR_LOG = "claude_stderr.log"

BACKEND_CHOICES = ("claude", "openai", "command")


def resolve_backend_name(explicit: str | None = None) -> str:
    name = (explicit or os.environ.get("VASP_AGENT_BACKEND") or "claude").strip().lower()
    aliases = {
        "claude-code": "claude",
        "claudecode": "claude",
        "anthropic": "claude",
        "openai-compatible": "openai",
        "openai_compatible": "openai",
        "generic": "openai",
        "cli": "command",
        "external": "command",
    }
    name = aliases.get(name, name)
    if name not in BACKEND_CHOICES:
        raise SystemExit(
            f"[agent] unknown backend {name!r}; choose one of {', '.join(BACKEND_CHOICES)} "
            "(or set VASP_AGENT_BACKEND)"
        )
    return name


@dataclass
class AgentOptions:
    """Backend-neutral session options."""

    workspace: str
    code_root: str
    system_prompt: str
    model: str | None = None
    resume: str | None = None
    tools: list[Any] = field(default_factory=list)
    add_dirs: list[str] = field(default_factory=list)
    backend: str = "claude"
    extra: dict[str, Any] = field(default_factory=dict)


class AgentBackend:
    """The subset of ``ClaudeSDKClient`` the runtime actually uses."""

    name = "base"

    async def connect(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    async def query(self, text: str) -> None:  # pragma: no cover
        raise NotImplementedError

    def receive_messages(self) -> AsyncIterator[Any]:  # pragma: no cover
        raise NotImplementedError

    async def receive_response(self) -> AsyncIterator[Any]:
        async for msg in self.receive_messages():
            yield msg
            if isinstance(msg, ResultMessage):
                break

    async def interrupt(self) -> None:  # pragma: no cover
        raise NotImplementedError

    async def disconnect(self) -> None:  # pragma: no cover
        raise NotImplementedError

    async def __aenter__(self) -> "AgentBackend":
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.disconnect()


# --------------------------------------------------------------------------
# Claude Code (unchanged behaviour, moved behind the interface)
# --------------------------------------------------------------------------

class ClaudeCodeBackend(AgentBackend):
    name = "claude"

    def __init__(self, options: AgentOptions) -> None:
        self.options = options
        self._client: Any = None
        self._stderr_first = True

    def _cli_stderr(self, line: str) -> None:
        print(f"[claude-code] {line}", file=sys.stderr, flush=True)
        path = Path(self.options.workspace) / CLAUDE_STDERR_LOG
        try:
            with path.open("w" if self._stderr_first else "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            self._stderr_first = False
        except OSError:
            pass

    def _sdk_options(self) -> Any:
        from claude_agent_sdk import ClaudeAgentOptions, create_sdk_mcp_server

        mcp_name = "vasp_agent"
        server = create_sdk_mcp_server(name=mcp_name, tools=self.options.tools)
        allowed = ["Skill"] + [f"mcp__{mcp_name}__{getattr(t, 'name', '')}" for t in self.options.tools]
        kwargs = {
            "cwd": self.options.workspace,
            "resume": self.options.resume,
            "add_dirs": self.options.add_dirs or None,
            "setting_sources": ["project"],
            "permission_mode": "bypassPermissions",
            "stderr": self._cli_stderr,
            "model": self.options.model,
            "cli_path": self.options.extra.get("cli_path"),
            "enable_file_checkpointing": True,
            "system_prompt": self.options.system_prompt,
            "mcp_servers": {mcp_name: server},
            "allowed_tools": allowed,
        }
        supported = inspect.signature(ClaudeAgentOptions).parameters
        return ClaudeAgentOptions(**{k: v for k, v in kwargs.items() if k in supported})

    async def connect(self) -> None:
        try:
            from claude_agent_sdk import ClaudeSDKClient
        except ImportError as exc:  # pragma: no cover
            raise ProcessError(
                "claude-agent-sdk is not installed. Install it, or run with "
                "`--agent-backend openai` / `--agent-backend command`."
            ) from exc
        self._client = ClaudeSDKClient(options=self._sdk_options())
        await self._client.connect()

    async def query(self, text: str) -> None:
        await self._client.query(text)

    def receive_messages(self) -> AsyncIterator[Any]:
        async def _gen() -> AsyncIterator[Any]:
            async for msg in self._client.receive_messages():
                yield from_sdk(msg)

        return _gen()

    async def interrupt(self) -> None:
        await self._client.interrupt()

    async def disconnect(self) -> None:
        if self._client is not None:
            await self._client.disconnect()
            self._client = None


# --------------------------------------------------------------------------
# OpenAI-compatible native agent loop
# --------------------------------------------------------------------------

def _python_type_to_schema(tp: Any) -> dict[str, Any]:
    if tp is str or tp is None:
        return {"type": "string"}
    if tp is bool:
        return {"type": "boolean"}
    if tp is int:
        return {"type": "integer"}
    if tp is float:
        return {"type": "number"}
    origin = get_origin(tp)
    if origin is Union:
        args = [a for a in get_args(tp) if a is not type(None)]
        return _python_type_to_schema(args[0]) if args else {"type": "string"}
    if origin in (list, tuple, set):
        args = get_args(tp)
        return {"type": "array", "items": _python_type_to_schema(args[0]) if args else {"type": "string"}}
    if origin in (dict,):
        return {"type": "object"}
    return {"type": "string"}


def _schema_from_input_schema(input_schema: Any) -> dict[str, Any]:
    """Translate an ``@tool`` input_schema (Python types) into JSON Schema."""
    if not isinstance(input_schema, dict):
        return {"type": "object", "properties": {}}
    properties: dict[str, Any] = {}
    required: list[str] = []
    for key, tp in input_schema.items():
        schema = _python_type_to_schema(tp)
        origin = get_origin(tp)
        optional = origin is Union and type(None) in get_args(tp)
        if not optional:
            required.append(key)
        properties[key] = schema
    out: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        out["required"] = required
    return out


def _sdk_tool_schema(tool: Any) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": getattr(tool, "name", ""),
            "description": getattr(tool, "description", ""),
            "parameters": _schema_from_input_schema(getattr(tool, "input_schema", {})),
        },
    }


def _tool_result_text(raw: Any) -> str:
    """Normalise an MCP-style tool return value to plain text."""
    if isinstance(raw, dict):
        content = raw.get("content")
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    parts.append(str(item.get("text") or item.get("content") or item))
                else:
                    parts.append(str(item))
            return "\n".join(parts)
        if "text" in raw:
            return str(raw["text"])
        return json.dumps(raw, ensure_ascii=False)
    return str(raw)


class OpenAIAgentBackend(AgentBackend):
    """A generic tool-calling agent on any OpenAI-compatible chat endpoint."""

    name = "openai"

    def __init__(self, options: AgentOptions) -> None:
        extra = options.extra
        self.options = options
        self.workspace = Path(options.workspace).resolve()
        self.code_root = Path(options.code_root).resolve()
        self.model = options.model or os.environ.get("VASP_AGENT_MODEL") or os.environ.get("LLM_MODEL")
        raw_base = (
            extra.get("base_url")
            or os.environ.get("VASP_AGENT_BASE_URL")
            or os.environ.get("LLM_API_BASE")
            or os.environ.get("OPENAI_BASE_URL")
        )
        self.base_url = _normalize_base(raw_base)
        self.api_key = (
            extra.get("api_key")
            or os.environ.get("VASP_AGENT_API_KEY")
            or os.environ.get("LLM_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
        )
        self.max_steps = int(os.environ.get("VASP_AGENT_MAX_STEPS") or 60)
        self.max_history_bytes = int(os.environ.get("VASP_AGENT_MAX_HISTORY_BYTES") or 400_000)
        self.session_id = options.resume or f"openai-{uuid.uuid4().hex[:12]}"
        self.history_path = self.workspace / ".agent_history.json"

        self._client: Any = None
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._task: Optional[asyncio.Task] = None
        self._messages: list[dict[str, Any]] = []
        self._turns = 0
        self._connected = False
        self._init_sent = False
        self._ctx = ToolContext(workspace=self.workspace, code_root=self.code_root)
        self._schemas = self._build_schemas()

    # -- setup ---------------------------------------------------------
    def _build_schemas(self) -> list[dict[str, Any]]:
        schemas = [
            {
                "type": "function",
                "function": {
                    "name": spec["name"],
                    "description": spec["description"],
                    "parameters": spec["parameters"],
                },
            }
            for spec in BUILTIN_TOOLS.values()
        ]
        for tool in self.options.tools:
            schemas.append(_sdk_tool_schema(tool))
        return schemas

    def _load_history(self) -> None:
        if not self.options.resume or not self.history_path.is_file():
            return
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(data, list):
            self._messages = [m for m in data if isinstance(m, dict)]

    def _save_history(self) -> None:
        try:
            payload = json.dumps(self._messages, ensure_ascii=False)
            if len(payload.encode("utf-8")) > self.max_history_bytes:
                # Drop whole turns from the front; starting mid-tool-call would
                # leave an orphaned `tool` message the API rejects.
                while self._messages and len(payload.encode("utf-8")) > self.max_history_bytes:
                    self._messages.pop(0)
                while self._messages and self._messages[0].get("role") != "user":
                    self._messages.pop(0)
                payload = json.dumps(self._messages, ensure_ascii=False)
            self.history_path.write_text(payload, encoding="utf-8")
        except OSError:
            pass

    async def connect(self) -> None:
        if not self.api_key:
            raise ProcessError(
                "openai backend needs an API key: set LLM_API_KEY (or VASP_AGENT_API_KEY) in .env"
            )
        if not self.model:
            raise ProcessError(
                "openai backend needs a model: set LLM_MODEL (or VASP_AGENT_MODEL) in .env or pass --model"
            )
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:  # pragma: no cover
            raise ProcessError("openai backend requires the `openai` package (pip install openai)") from exc
        self._client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url, timeout=600.0, max_retries=2)
        self._load_history()
        self._connected = True

    # -- agent loop ----------------------------------------------------
    async def query(self, text: str) -> None:
        if not self._connected:
            await self.connect()
        if self._task and not self._task.done():
            await self.interrupt()
        self._task = asyncio.create_task(self._run_turn(text))

    async def _run_turn(self, text: str) -> None:
        started = time.monotonic()
        try:
            if not self._init_sent:
                self._init_sent = True
                await self._emit(
                    SystemMessage(
                        subtype="init",
                        data={
                            "session_id": self.session_id,
                            "model": self.model,
                            "backend": "openai",
                            "cwd": str(self.workspace),
                        },
                    )
                )
            self._messages.append({"role": "user", "content": text})
            final_text = ""
            stop_reason = None
            steps = 0
            for steps in range(1, self.max_steps + 1):
                response = await self._client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "system", "content": self.options.system_prompt}] + self._messages,
                    tools=self._schemas or None,
                    tool_choice="auto" if self._schemas else None,
                )
                choice = response.choices[0] if response.choices else None
                if choice is None:
                    raise RuntimeError("the endpoint returned no choices")
                message = choice.message
                stop_reason = choice.finish_reason or stop_reason
                content = message.content or ""
                calls = list(getattr(message, "tool_calls", None) or [])

                blocks: list[Any] = []
                if content:
                    blocks.append(TextBlock(text=content))
                    final_text = content
                for call in calls:
                    try:
                        parsed = json.loads(call.function.arguments or "{}")
                    except json.JSONDecodeError:
                        parsed = {"__raw_arguments__": call.function.arguments}
                    if not isinstance(parsed, dict):
                        parsed = {"value": parsed}
                    blocks.append(ToolUseBlock(id=call.id, name=call.function.name, input=parsed))
                if blocks:
                    await self._emit(AssistantMessage(content=blocks, model=self.model))

                assistant_turn: dict[str, Any] = {"role": "assistant", "content": content or ""}
                if calls:
                    assistant_turn["tool_calls"] = [
                        {
                            "id": c.id,
                            "type": "function",
                            "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"},
                        }
                        for c in calls
                    ]
                self._messages.append(assistant_turn)

                if not calls:
                    break

                for call in calls:
                    output, is_error = await self._execute(call.function.name, parsed=_safe_args(call))
                    await self._emit(
                        UserMessage(
                            content=[ToolResultBlock(tool_use_id=call.id, content=output, is_error=is_error)]
                        )
                    )
                    self._messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
                self._save_history()
            else:
                final_text = final_text or f"Stopped after {self.max_steps} steps without a final answer."

            self._turns += 1
            self._save_history()
            await self._emit(
                ResultMessage(
                    subtype="success",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    num_turns=steps,
                    session_id=self.session_id,
                    result=final_text,
                    stop_reason=stop_reason,
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._emit(
                ResultMessage(
                    subtype="error_during_execution",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    is_error=True,
                    num_turns=self._turns,
                    session_id=self.session_id,
                    result=f"{type(exc).__name__}: {exc}",
                )
            )

    async def _execute(self, name: str, parsed: dict[str, Any]) -> tuple[str, bool]:
        if name in BUILTIN_TOOLS:
            return await run_builtin(name, parsed, self._ctx)
        for tool in self.options.tools:
            if getattr(tool, "name", None) == name:
                try:
                    raw = tool.handler(parsed)
                    if asyncio.iscoroutine(raw):
                        raw = await raw
                    is_error = isinstance(raw, dict) and bool(raw.get("is_error"))
                    return _tool_result_text(raw), is_error
                except Exception as exc:
                    return f"{name} failed: {type(exc).__name__}: {exc}", True
        return f"unknown tool: {name}", True

    # -- streaming -----------------------------------------------------
    async def _emit(self, message: Any) -> None:
        await self._queue.put(message)

    def receive_messages(self) -> AsyncIterator[Any]:
        async def _gen() -> AsyncIterator[Any]:
            while True:
                item = await self._queue.get()
                if item is None:
                    break
                yield item

        return _gen()

    async def interrupt(self) -> None:
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        # Drop messages produced by the cancelled turn, then tell the scheduler it ended.
        while not self._queue.empty():
            with suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()
        await self._emit(
            ResultMessage(
                subtype="interrupted",
                is_error=False,
                num_turns=self._turns,
                session_id=self.session_id,
                result="Interrupted by user.",
            )
        )

    async def disconnect(self) -> None:
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        terminate_background(self._ctx)
        self._save_history()
        self._connected = False
        with suppress(asyncio.QueueFull):
            await self._queue.put(None)


def _safe_args(call: Any) -> dict[str, Any]:
    try:
        parsed = json.loads(call.function.arguments or "{}")
    except json.JSONDecodeError:
        return {"__raw_arguments__": call.function.arguments}
    return parsed if isinstance(parsed, dict) else {"value": parsed}


def _normalize_base(raw: str | None) -> str | None:
    if not raw:
        return None
    base = raw.strip().rstrip("/")
    for suffix in ("/chat/completions", "/completions"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
    return base or None


# --------------------------------------------------------------------------
# External agent CLI
# --------------------------------------------------------------------------

class ExternalCLIBackend(AgentBackend):
    """Run any agent CLI as a subprocess.

    ``VASP_AGENT_CLI_COMMAND`` is a shell template. ``{prompt}`` is substituted
    when present; otherwise the prompt is written to stdin. ``{workspace}`` and
    ``{model}`` are also substituted.

    ``VASP_AGENT_CLI_OUTPUT`` selects parsing:

    ``text`` (default)
        stdout is returned as one assistant message when the process exits.
    ``jsonl``
        each line is parsed as a JSON event; ``assistant``/``message`` events
        become assistant text, ``result`` sets the final result. Unknown shapes
        fall back to plain text.
    """

    name = "command"

    def __init__(self, options: AgentOptions) -> None:
        self.options = options
        self.workspace = Path(options.workspace).resolve()
        self.command = options.extra.get("command") or os.environ.get("VASP_AGENT_CLI_COMMAND") or ""
        self.output_mode = (os.environ.get("VASP_AGENT_CLI_OUTPUT") or "text").strip().lower()
        self.session_id = options.resume or f"cli-{uuid.uuid4().hex[:12]}"
        self._queue: asyncio.Queue[Any] = asyncio.Queue()
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._task: Optional[asyncio.Task] = None
        self._connected = False
        self._init_sent = False

    def _render(self, prompt: str) -> tuple[str, bool]:
        tmpl = self.command
        has_prompt = "{prompt}" in tmpl
        cmd = (
            tmpl.replace("{prompt}", shlex.quote(prompt))
            .replace("{workspace}", shlex.quote(str(self.workspace)))
            .replace("{model}", shlex.quote(self.options.model or ""))
        )
        return cmd, has_prompt

    async def connect(self) -> None:
        if not self.command:
            raise ProcessError(
                "command backend needs VASP_AGENT_CLI_COMMAND, e.g. "
                "'codex exec --skip-git-repo-check -' or 'gemini -p {prompt}'"
            )
        self._connected = True

    async def query(self, text: str) -> None:
        if not self._connected:
            await self.connect()
        if self._task and not self._task.done():
            await self.interrupt()
        self._task = asyncio.create_task(self._run(text))

    async def _run(self, prompt: str) -> None:
        started = time.monotonic()
        if not self._init_sent:
            self._init_sent = True
            await self._queue.put(
                SystemMessage(
                    subtype="init",
                    data={"session_id": self.session_id, "backend": "command", "command": self.command},
                )
            )
        cmd, has_prompt = self._render(prompt)
        env = os.environ.copy()
        env.setdefault("VASP_AGENT_WORKSPACE", str(self.workspace))
        try:
            self._proc = await asyncio.create_subprocess_shell(
                cmd,
                cwd=str(self.workspace),
                env=env,
                stdin=asyncio.subprocess.DEVNULL if has_prompt else asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
            )
            if not has_prompt and self._proc.stdin is not None:
                self._proc.stdin.write((prompt + "\n").encode())
                with suppress(Exception):
                    self._proc.stdin.close()

            buffer: list[str] = []
            result_text: str | None = None
            assert self._proc.stdout is not None
            async for raw in self._proc.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                if self.output_mode != "jsonl":
                    buffer.append(line)
                    print(line, flush=True)
                    continue
                text, final = _parse_jsonl_event(line)
                if text:
                    await self._queue.put(AssistantMessage(content=[TextBlock(text=text)], model=None))
                if final is not None:
                    result_text = final
            returncode = await self._proc.wait()
            tail = "\n".join(buffer[-200:])
            final_text = result_text if result_text is not None else tail
            await self._queue.put(
                ResultMessage(
                    subtype="success" if returncode == 0 else "error_during_execution",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    is_error=returncode != 0,
                    num_turns=1,
                    session_id=self.session_id,
                    result=final_text or None,
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._queue.put(
                ResultMessage(
                    subtype="error_during_execution",
                    duration_ms=int((time.monotonic() - started) * 1000),
                    is_error=True,
                    num_turns=0,
                    session_id=self.session_id,
                    result=f"{type(exc).__name__}: {exc}",
                )
            )
        finally:
            self._proc = None

    def receive_messages(self) -> AsyncIterator[Any]:
        async def _gen() -> AsyncIterator[Any]:
            while True:
                item = await self._queue.get()
                if item is None:
                    break
                yield item

        return _gen()

    async def interrupt(self) -> None:
        proc = self._proc
        if proc is not None and proc.returncode is None:
            with suppress(ProcessLookupError, OSError):
                os.killpg(os.getpgid(proc.pid), 15)
            with suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=5)
        await self._cancel_task()
        await self._queue.put(
            ResultMessage(
                subtype="interrupted",
                num_turns=0,
                session_id=self.session_id,
                result="Interrupted by user.",
            )
        )

    async def _cancel_task(self) -> None:
        task = self._task
        self._task = None
        if task and not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await task
        while not self._queue.empty():
            with suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()

    async def disconnect(self) -> None:
        proc = self._proc
        if proc is not None and proc.returncode is None:
            with suppress(ProcessLookupError, OSError):
                os.killpg(os.getpgid(proc.pid), 15)
            with suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=5)
        await self._cancel_task()
        self._connected = False
        with suppress(asyncio.QueueFull):
            await self._queue.put(None)


def _parse_jsonl_event(line: str) -> tuple[str | None, str | None]:
    """Best-effort parse of one agent-CLI JSON event. Returns (text, final_result)."""
    line = line.strip()
    if not line:
        return None, None
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return line, None
    if not isinstance(obj, dict):
        return None, None
    kind = str(obj.get("type") or obj.get("event") or "").lower()

    if kind == "result":
        for key in ("result", "text", "content", "output"):
            value = obj.get(key)
            if isinstance(value, str):
                return None, value
        return None, None
    if kind in ("error", "failed", "failure"):
        msg = obj.get("error") or obj.get("message") or obj.get("text")
        return (str(msg) if msg else None), None

    message = obj.get("message")
    if isinstance(message, dict):
        content = message.get("content")
        if isinstance(content, list):
            parts = [
                str(item.get("text"))
                for item in content
                if isinstance(item, dict) and item.get("text")
            ]
            return ("\n".join(parts) or None), None
        if isinstance(content, str) and content.strip():
            return content, None
    for key in ("text", "content", "delta", "output"):
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            return value, None
    return None, None


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------

_BACKENDS = {
    "claude": ClaudeCodeBackend,
    "openai": OpenAIAgentBackend,
    "command": ExternalCLIBackend,
}


def create_agent_client(options: AgentOptions | Any = None, **kwargs: Any) -> AgentBackend:
    """Instantiate the configured backend.

    Accepts either an :class:`AgentOptions` or keyword arguments, so existing
    ``ClaudeSDKClient(options=...)`` call sites only need the factory swapped in.
    """
    if options is None:
        options = AgentOptions(**kwargs)
    elif not isinstance(options, AgentOptions):
        raise TypeError(f"create_agent_client expects AgentOptions, got {type(options).__name__}")
    name = resolve_backend_name(getattr(options, "backend", None))
    options.backend = name
    cls = _BACKENDS[name]
    return cls(options)
