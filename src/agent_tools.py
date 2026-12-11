"""Built-in tools for backends that do not ship their own harness.

Claude Code brings Bash/Read/Write/Edit/Glob/Grep/Skill for free. The generic
OpenAI-compatible backend has to provide them itself, otherwise the system
prompt (which is written against those tools) would be describing capabilities
that do not exist.

Every handler returns ``(text, is_error)``. Paths are resolved relative to the
session workspace, matching the shell ``cwd`` Claude Code uses.
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import re
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

MAX_OUTPUT_CHARS = 40_000
MAX_READ_LINES = 2_000


@dataclass
class ToolContext:
    workspace: Path
    code_root: Path
    background: dict[str, dict[str, Any]] = field(default_factory=dict)

    def resolve(self, raw: str | None, *, base: Path | None = None) -> Path:
        if not raw:
            return Path(base or self.workspace)
        p = Path(raw).expanduser()
        return p if p.is_absolute() else Path(base or self.workspace) / p


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated, {len(text) - limit} more characters]"


def _child_env(ctx: ToolContext) -> dict[str, str]:
    env = os.environ.copy()
    env["VASP_AGENT_WORKSPACE"] = str(ctx.workspace)
    return env


# --------------------------------------------------------------------------
# Bash
# --------------------------------------------------------------------------

async def _bash(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    command = str(args.get("command") or "").strip()
    if not command:
        return "bash: empty command", True
    timeout = float(args.get("timeout") or 120)
    background = bool(args.get("run_in_background"))

    if background:
        task_id = str(args.get("task_id") or f"bg-{uuid.uuid4().hex[:8]}")
        log_dir = ctx.workspace / ".agent_bg"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"{task_id}.log"
        fh = open(log_path, "w", encoding="utf-8")
        proc = subprocess.Popen(  # noqa: S603 - the user explicitly asked for a shell
            ["bash", "-lc", command],
            cwd=str(ctx.workspace),
            env=_child_env(ctx),
            stdout=fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        ctx.background[task_id] = {
            "pid": proc.pid,
            "log": log_path,
            "command": command,
            "started": time.time(),
            "proc": proc,
            "fh": fh,
        }
        return (
            f"started in background: task_id={task_id} pid={proc.pid}\n"
            f"log: {log_path}\nUse TaskOutput(task_id=\"{task_id}\") to read it.",
            False,
        )

    def _run() -> tuple[int, str]:
        proc = subprocess.run(  # noqa: S602
            ["bash", "-lc", command],
            cwd=str(ctx.workspace),
            env=_child_env(ctx),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        return proc.returncode, out

    try:
        code, out = await asyncio.to_thread(_run)
    except subprocess.TimeoutExpired:
        return f"bash: timed out after {timeout:g}s\n{command}", True
    except OSError as exc:
        return f"bash: {exc}", True
    footer = f"\n[exit code {code}]"
    return _truncate(out + footer).strip(), code != 0


async def _task_output(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    task_id = str(args.get("task_id") or "")
    entry = ctx.background.get(task_id)
    if entry is None:
        known = ", ".join(ctx.background) or "(none)"
        return f"TaskOutput: unknown task_id {task_id!r}; running tasks: {known}", True
    log_path: Path = entry["log"]
    proc: subprocess.Popen = entry["proc"]
    alive = proc.poll() is None
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return f"TaskOutput: cannot read {log_path}: {exc}", True
    status = "running" if alive else f"exited({proc.returncode})"
    tail = "\n".join(text.splitlines()[-400:])
    return f"task_id={task_id} status={status} pid={entry['pid']}\n{_truncate(tail, 20_000)}", False


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------

async def _read(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    path = ctx.resolve(args.get("file_path") or args.get("path"))
    if path.is_dir():
        return f"read: {path} is a directory (use Glob or Bash `ls`)", True
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return f"read: no such file: {path}", True
    except OSError as exc:
        return f"read: {exc}", True
    lines = text.splitlines()
    offset = max(int(args.get("offset") or 0), 0)
    limit = int(args.get("limit") or MAX_READ_LINES)
    window = lines[offset : offset + limit]
    numbered = "\n".join(f"{i + offset + 1}\t{line[:2000]}" for i, line in enumerate(window))
    header = f"# {path} ({len(lines)} lines)"
    return _truncate(header + "\n" + numbered), False


async def _write(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    path = ctx.resolve(args.get("file_path") or args.get("path"))
    content = args.get("content")
    if content is None:
        return "write: missing content", True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(content), encoding="utf-8")
    except OSError as exc:
        return f"write: {exc}", True
    return f"wrote {len(str(content).encode('utf-8'))} bytes to {path}", False


async def _edit(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    path = ctx.resolve(args.get("file_path") or args.get("path"))
    old = args.get("old_string")
    new = args.get("new_string")
    if old is None or new is None:
        return "edit: old_string and new_string are required", True
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return f"edit: no such file: {path}", True
    count = text.count(str(old))
    if count == 0:
        return f"edit: old_string not found in {path}", True
    if count > 1 and not args.get("replace_all"):
        return (
            f"edit: old_string appears {count} times in {path}; pass replace_all=true "
            "or include more surrounding context",
            True,
        )
    text = text.replace(str(old), str(new)) if args.get("replace_all") else text.replace(str(old), str(new), 1)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return f"edit: {exc}", True
    replaced = count if args.get("replace_all") else 1
    return f"edited {path} ({replaced} replacement(s))", False


async def _glob(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    pattern = str(args.get("pattern") or "")
    if not pattern:
        return "glob: empty pattern", True
    base = ctx.resolve(args.get("path"))
    try:
        matches = sorted(str(p) for p in base.glob(pattern) if p.is_file())
    except (OSError, ValueError) as exc:
        return f"glob: {exc}", True
    if not matches:
        return f"glob: no files matching {pattern!r} under {base}", False
    return _truncate("\n".join(matches[:500]) + ("\n..." if len(matches) > 500 else "")), False


async def _grep(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    pattern = str(args.get("pattern") or "")
    if not pattern:
        return "grep: empty pattern", True
    base = ctx.resolve(args.get("path"))
    glob_pat = args.get("glob")
    flags = re.IGNORECASE if args.get("-i") or args.get("ignore_case") else 0
    try:
        rx = re.compile(pattern, flags)
    except re.error as exc:
        return f"grep: bad regex: {exc}", True

    hits: list[str] = []
    files = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file()]
    for p in files:
        if glob_pat and not fnmatch.fnmatch(p.name, str(glob_pat)):
            continue
        try:
            if p.stat().st_size > 5_000_000:
                continue
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                for no, line in enumerate(fh, 1):
                    if rx.search(line):
                        hits.append(f"{p}:{no}:{line.rstrip()[:400]}")
                        if len(hits) >= 300:
                            break
        except OSError:
            continue
        if len(hits) >= 300:
            break
    if not hits:
        return f"grep: no matches for {pattern!r}", False
    return _truncate("\n".join(hits)), False


# --------------------------------------------------------------------------
# Skills / todos
# --------------------------------------------------------------------------

async def _skill(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    name = str(args.get("skill") or args.get("name") or "").strip()
    if not name:
        return "skill: missing skill name", True
    candidates = [
        ctx.code_root / ".claude" / "skills" / name / "SKILL.md",
        ctx.workspace / ".claude" / "skills" / name / "SKILL.md",
        ctx.code_root / ".claude" / "skills" / f"{name}.md",
    ]
    for path in candidates:
        if path.is_file():
            try:
                body = path.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                return f"skill: {exc}", True
            return _truncate(f"# Loaded skill: {name}\n# Source: {path}\n\n{body}", 60_000), False
    available = sorted(p.parent.name for p in (ctx.code_root / ".claude" / "skills").glob("*/SKILL.md"))
    return f"skill: unknown skill {name!r}. Available: {', '.join(available)}", True


async def _todo(args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    todos = args.get("todos")
    if not isinstance(todos, list):
        return "todowrite: todos must be a list", True
    path = ctx.workspace / ".agent_todos.json"
    try:
        path.write_text(json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    lines = [f"- [{t.get('status')}] {t.get('content')}" for t in todos if isinstance(t, dict)]
    return "todos updated:\n" + "\n".join(lines), False


SPECS: list[dict[str, Any]] = [
    {
        "name": "Bash",
        "description": (
            "Run a shell command with the session workspace as cwd. Returns combined stdout/stderr and the exit code. "
            "Use run_in_background=true for long jobs (VASP, mpirun) and then poll with TaskOutput."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "Shell command to run."},
                "timeout": {"type": "number", "description": "Seconds before the foreground command is killed (default 120)."},
                "run_in_background": {"type": "boolean", "description": "Return immediately and keep the process running."},
                "task_id": {"type": "string", "description": "Optional id for a background task."},
            },
            "required": ["command"],
        },
        "handler": _bash,
    },
    {
        "name": "TaskOutput",
        "description": "Read the accumulated output of a background task started by Bash (run_in_background=true).",
        "parameters": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
        "handler": _task_output,
    },
    {
        "name": "Read",
        "description": "Read a text file, with line numbers. offset/limit select a line window.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "offset": {"type": "integer", "description": "0-based first line."},
                "limit": {"type": "integer", "description": "Maximum number of lines (default 2000)."},
            },
            "required": ["file_path"],
        },
        "handler": _read,
    },
    {
        "name": "Write",
        "description": "Create or overwrite a text file. Parent directories are created automatically.",
        "parameters": {
            "type": "object",
            "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["file_path", "content"],
        },
        "handler": _write,
    },
    {
        "name": "Edit",
        "description": "Replace an exact string in a file. old_string must be unique unless replace_all is true.",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
                "replace_all": {"type": "boolean"},
            },
            "required": ["file_path", "old_string", "new_string"],
        },
        "handler": _edit,
    },
    {
        "name": "Glob",
        "description": "List files matching a glob pattern under a directory (default: the workspace).",
        "parameters": {
            "type": "object",
            "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}},
            "required": ["pattern"],
        },
        "handler": _glob,
    },
    {
        "name": "Grep",
        "description": "Search file contents with a Python regular expression. Optional glob filters file names.",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "path": {"type": "string"},
                "glob": {"type": "string", "description": "e.g. '*.py'"},
                "ignore_case": {"type": "boolean"},
            },
            "required": ["pattern"],
        },
        "handler": _grep,
    },
    {
        "name": "Skill",
        "description": "Load a project skill by name; returns its SKILL.md instructions. Use this before running skill scripts.",
        "parameters": {
            "type": "object",
            "properties": {"skill": {"type": "string"}},
            "required": ["skill"],
        },
        "handler": _skill,
    },
    {
        "name": "TodoWrite",
        "description": "Record/update the task checklist for the current turn.",
        "parameters": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string"},
                            "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]},
                        },
                    },
                }
            },
            "required": ["todos"],
        },
        "handler": _todo,
    },
]

BUILTIN_TOOLS: dict[str, dict[str, Any]] = {spec["name"]: spec for spec in SPECS}


@dataclass
class LocalTool:
    """Stand-in for ``claude_agent_sdk.tool``'s SdkMcpTool when the SDK is absent."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Awaitable[Any]]

    async def __call__(self, args: dict[str, Any]) -> Any:
        return await self.handler(args)


def tool(name: str, description: str, input_schema: dict[str, Any]):
    """Minimal local version of the SDK's ``@tool`` decorator."""

    def decorator(fn: Callable[[dict[str, Any]], Awaitable[Any]]) -> LocalTool:
        return LocalTool(name=name, description=description, input_schema=input_schema, handler=fn)

    return decorator


async def run_builtin(name: str, args: dict[str, Any], ctx: ToolContext) -> tuple[str, bool]:
    spec = BUILTIN_TOOLS.get(name)
    if spec is None:
        return f"unknown tool: {name}", True
    handler: Callable[[dict[str, Any], ToolContext], Awaitable[tuple[str, bool]]] = spec["handler"]
    try:
        return await handler(args, ctx)
    except Exception as exc:  # a tool crash must not kill the agent loop
        return f"{name} failed: {type(exc).__name__}: {exc}", True


def terminate_background(ctx: ToolContext) -> None:
    for entry in list(ctx.background.values()):
        proc = entry.get("proc")
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError):
                try:
                    proc.terminate()
                except OSError:
                    pass
        fh = entry.get("fh")
        if fh is not None:
            try:
                fh.close()
            except OSError:
                pass
