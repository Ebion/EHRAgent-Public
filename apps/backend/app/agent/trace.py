"""In-process tool call tracing (example).

We use this to support evaluation assertions (tool selection + arguments)
independent of the underlying agent runtime.

This is intentionally simple and local-only.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    arguments: dict


_tool_trace: ContextVar[list[ToolCallRecord]] = ContextVar("tool_trace", default=[])


def reset_trace() -> None:
    lst = _tool_trace.get(None)
    if lst is not None:
        lst.clear()
    else:
        _tool_trace.set([])


def record(name: str, arguments: dict) -> None:
    # Append in-place so the mutation is visible across async task boundaries.
    # ContextVar.set() inside a child asyncio task creates a task-local binding
    # that is never propagated back; mutating the shared list object avoids that.
    lst = _tool_trace.get(None)
    if lst is None:
        lst = []
        _tool_trace.set(lst)
    lst.append(ToolCallRecord(name=name, arguments=arguments))


def get_trace() -> list[ToolCallRecord]:
    return list(_tool_trace.get() or [])
