from __future__ import annotations

import copy
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Awaitable, Callable

from .workspace import Workspace, file_resource, kv_resource


ReadSet = dict[str, int]
WriteSet = set[str]
ForwardFn = Callable[[Workspace, dict[str, Any]], Awaitable["ToolEffect"]]
InverseFn = Callable[[Workspace, dict[str, Any]], Awaitable["ToolEffect"]]
ResourceDecl = Callable[[dict[str, Any]], set[str]]


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    agent_id: str
    logical_order: int
    tool_name: str
    args: dict[str, Any]
    replay_of: str | None = None
    attempt: int = 0

    def replay(self, call_id: str) -> "ToolCall":
        return replace(
            self,
            call_id=call_id,
            replay_of=self.replay_of or self.call_id,
            attempt=self.attempt + 1,
        )


@dataclass
class ToolEffect:
    return_value: Any = None
    read_set: ReadSet = field(default_factory=dict)
    write_set: WriteSet = field(default_factory=set)
    undo_payload: dict[str, Any] = field(default_factory=dict)
    before_snapshot: dict[str, dict[str, Any]] = field(default_factory=dict)
    after_snapshot: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class ToolResult:
    call: ToolCall
    read_set: ReadSet
    write_set: WriteSet
    undo_payload: dict[str, Any]
    before_snapshot: dict[str, dict[str, Any]]
    after_snapshot: dict[str, dict[str, Any]]
    return_value: Any
    status: str
    start_time: float
    end_time: float
    phase: str = "forward"
    error: str | None = None

    @property
    def duration_ms(self) -> float:
        return (self.end_time - self.start_time) * 1000.0


@dataclass(frozen=True)
class Tool:
    name: str
    forward: ForwardFn
    inverse: InverseFn | None = None
    read_resources: ResourceDecl = lambda args: set()
    write_resources: ResourceDecl = lambda args: set()
    description: str = ""


class ToolRegistry:
    """ToolSmith-style registry of footprint-declared undoable tools."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"tool {tool.name!r} is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise KeyError(f"unknown tool {name!r}") from exc

    def names(self) -> list[str]:
        return sorted(self._tools)

    async def execute(
        self, call: ToolCall, workspace: Workspace, *, phase: str = "forward"
    ) -> ToolResult:
        tool = self.get(call.tool_name)
        start = time.perf_counter()
        try:
            effect = await tool.forward(workspace, copy.deepcopy(call.args))
            status = "ok"
            error = None
        except Exception as exc:  # pragma: no cover - defensive path
            effect = ToolEffect()
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
        end = time.perf_counter()
        return ToolResult(
            call=call,
            read_set=dict(effect.read_set),
            write_set=set(effect.write_set),
            undo_payload=copy.deepcopy(effect.undo_payload),
            before_snapshot=copy.deepcopy(effect.before_snapshot),
            after_snapshot=copy.deepcopy(effect.after_snapshot),
            return_value=copy.deepcopy(effect.return_value),
            status=status,
            start_time=start,
            end_time=end,
            phase=phase,
            error=error,
        )

    async def undo(self, result: ToolResult, workspace: Workspace) -> ToolResult:
        tool = self.get(result.call.tool_name)
        start = time.perf_counter()
        undo_call = ToolCall(
            call_id=f"undo:{result.call.call_id}",
            agent_id=result.call.agent_id,
            logical_order=result.call.logical_order,
            tool_name=result.call.tool_name,
            args=copy.deepcopy(result.call.args),
            replay_of=result.call.call_id,
            attempt=result.call.attempt,
        )
        if tool.inverse is None or not result.undo_payload:
            end = time.perf_counter()
            return ToolResult(
                call=undo_call,
                read_set={},
                write_set=set(),
                undo_payload={},
                before_snapshot={},
                after_snapshot={},
                return_value=None,
                status="noop",
                start_time=start,
                end_time=end,
                phase="undo",
            )
        try:
            effect = await tool.inverse(workspace, copy.deepcopy(result.undo_payload))
            status = "ok"
            error = None
        except Exception as exc:  # pragma: no cover - defensive path
            effect = ToolEffect()
            status = "error"
            error = f"{type(exc).__name__}: {exc}"
        end = time.perf_counter()
        return ToolResult(
            call=undo_call,
            read_set=dict(effect.read_set),
            write_set=set(effect.write_set),
            undo_payload={},
            before_snapshot=copy.deepcopy(effect.before_snapshot),
            after_snapshot=copy.deepcopy(effect.after_snapshot),
            return_value=copy.deepcopy(effect.return_value),
            status=status,
            start_time=start,
            end_time=end,
            phase="undo",
            error=error,
        )


async def _restore_inverse(workspace: Workspace, payload: dict[str, Any]) -> ToolEffect:
    resources = payload.get("resources", {})
    before = await workspace.snapshot_resources(resources.keys())
    touched = await workspace.restore_many(resources, reason="undo")
    after = await workspace.snapshot_resources(touched)
    return ToolEffect(write_set=touched, before_snapshot=before, after_snapshot=after)


async def _kv_get(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    key = args["key"]
    value, version = await workspace.kv_get(key)
    return ToolEffect(return_value=value, read_set={kv_resource(key): version})


async def _kv_put(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    key = args["key"]
    resource = kv_resource(key)
    before = await workspace.snapshot_resources([resource])
    await workspace.kv_put(key, args["value"])
    after = await workspace.snapshot_resources([resource])
    return ToolEffect(
        write_set={resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


async def _kv_increment(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    key = args["key"]
    delta = args.get("delta", 1)
    resource = kv_resource(key)
    before = await workspace.snapshot_resources([resource])
    old_value, version = await workspace.kv_get(key)
    new_value = (old_value or 0) + delta
    await workspace.kv_put(key, new_value)
    after = await workspace.snapshot_resources([resource])
    return ToolEffect(
        return_value=new_value,
        read_set={resource: version},
        write_set={resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


async def _read_file(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    path = args["path"]
    content, version = await workspace.file_read(path)
    return ToolEffect(return_value=content, read_set={file_resource(path): version})


async def _write_file(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    path = args["path"]
    resource = file_resource(path)
    before = await workspace.snapshot_resources([resource])
    await workspace.file_write(path, args["content"])
    after = await workspace.snapshot_resources([resource])
    return ToolEffect(
        write_set={resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


async def _append_file(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    path = args["path"]
    resource = file_resource(path)
    before = await workspace.snapshot_resources([resource])
    old_content, version = await workspace.file_read(path)
    await workspace.file_write(path, old_content + args["text"])
    after = await workspace.snapshot_resources([resource])
    return ToolEffect(
        read_set={resource: version},
        write_set={resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


async def _replace_in_file(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    path = args["path"]
    old = args["old"]
    new = args["new"]
    count = int(args.get("count", -1))
    resource = file_resource(path)
    before = await workspace.snapshot_resources([resource])
    content, version = await workspace.file_read(path)
    if count < 0:
        updated = content.replace(old, new)
    else:
        updated = content.replace(old, new, count)
    await workspace.file_write(path, updated)
    after = await workspace.snapshot_resources([resource])
    return ToolEffect(
        return_value={"replacements": content.count(old) if count < 0 else min(content.count(old), count)},
        read_set={resource: version},
        write_set={resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


async def _kv_compute_total(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    quantity_key = args["quantity_key"]
    price_key = args["price_key"]
    output_key = args["output_key"]
    quantity_resource = kv_resource(quantity_key)
    price_resource = kv_resource(price_key)
    output_resource = kv_resource(output_key)
    before = await workspace.snapshot_resources([output_resource])
    quantity, quantity_version = await workspace.kv_get(quantity_key)
    price, price_version = await workspace.kv_get(price_key)
    total = (quantity or 0) * (price or 0)
    await workspace.kv_put(output_key, total)
    after = await workspace.snapshot_resources([output_resource])
    return ToolEffect(
        return_value=total,
        read_set={quantity_resource: quantity_version, price_resource: price_version},
        write_set={output_resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


def _first_function_name(source: str) -> str:
    match = re.search(r"^def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", source, re.MULTILINE)
    return match.group(1) if match else "unknown"


async def _sync_readme_symbol(workspace: Workspace, args: dict[str, Any]) -> ToolEffect:
    source_path = args["source_path"]
    readme_path = args["readme_path"]
    marker = args.get("marker", "Primary total function")
    source_resource = file_resource(source_path)
    readme_resource = file_resource(readme_path)
    before = await workspace.snapshot_resources([readme_resource])
    source, source_version = await workspace.file_read(source_path)
    symbol = _first_function_name(source)
    content = f"# Mini App\n\n{marker}: {symbol}\n"
    await workspace.file_write(readme_path, content)
    after = await workspace.snapshot_resources([readme_resource])
    return ToolEffect(
        return_value=symbol,
        read_set={source_resource: source_version},
        write_set={readme_resource},
        undo_payload={"resources": before},
        before_snapshot=before,
        after_snapshot=after,
    )


def register_default_tools(registry: ToolRegistry | None = None) -> ToolRegistry:
    registry = registry or ToolRegistry()
    registry.register(
        Tool(
            name="kv_get",
            forward=_kv_get,
            read_resources=lambda args: {kv_resource(args["key"])},
            description="Read a KV value and record the observed version.",
        )
    )
    registry.register(
        Tool(
            name="kv_put",
            forward=_kv_put,
            inverse=_restore_inverse,
            write_resources=lambda args: {kv_resource(args["key"])},
            description="Blind KV write with snapshot-based undo.",
        )
    )
    registry.register(
        Tool(
            name="kv_increment",
            forward=_kv_increment,
            inverse=_restore_inverse,
            read_resources=lambda args: {kv_resource(args["key"])},
            write_resources=lambda args: {kv_resource(args["key"])},
            description="Read-modify-write KV increment.",
        )
    )
    registry.register(
        Tool(
            name="read_file",
            forward=_read_file,
            read_resources=lambda args: {file_resource(args["path"])},
            description="Read a file and record the observed version.",
        )
    )
    registry.register(
        Tool(
            name="write_file",
            forward=_write_file,
            inverse=_restore_inverse,
            write_resources=lambda args: {file_resource(args["path"])},
            description="Blind file write with snapshot-based undo.",
        )
    )
    registry.register(
        Tool(
            name="append_file",
            forward=_append_file,
            inverse=_restore_inverse,
            read_resources=lambda args: {file_resource(args["path"])},
            write_resources=lambda args: {file_resource(args["path"])},
            description="Append text to a file.",
        )
    )
    registry.register(
        Tool(
            name="replace_in_file",
            forward=_replace_in_file,
            inverse=_restore_inverse,
            read_resources=lambda args: {file_resource(args["path"])},
            write_resources=lambda args: {file_resource(args["path"])},
            description="Replace text in a file.",
        )
    )
    registry.register(
        Tool(
            name="kv_compute_total",
            forward=_kv_compute_total,
            inverse=_restore_inverse,
            read_resources=lambda args: {
                kv_resource(args["quantity_key"]),
                kv_resource(args["price_key"]),
            },
            write_resources=lambda args: {kv_resource(args["output_key"])},
            description="Semantic KV tool: compute total from current quantity and price.",
        )
    )
    registry.register(
        Tool(
            name="sync_readme_symbol",
            forward=_sync_readme_symbol,
            inverse=_restore_inverse,
            read_resources=lambda args: {file_resource(args["source_path"])},
            write_resources=lambda args: {file_resource(args["readme_path"])},
            description="Semantic file tool: update README from the current source symbol.",
        )
    )
    return registry
