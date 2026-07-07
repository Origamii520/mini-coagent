from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .tools import ToolRegistry, ToolResult
from .workspace import Workspace


@dataclass
class ReplayReport:
    affected_call_ids: set[str] = field(default_factory=set)
    undo_results: list[ToolResult] = field(default_factory=list)
    replay_results: list[ToolResult] = field(default_factory=list)

    @property
    def undo_count(self) -> int:
        return len([r for r in self.undo_results if r.status == "ok" and r.write_set])

    @property
    def replay_count(self) -> int:
        return len([r for r in self.replay_results if r.status == "ok"])


async def undo_and_replay(
    *,
    workspace: Workspace,
    registry: ToolRegistry,
    results: list[ToolResult],
    affected_ids: set[str],
    next_call_id: Callable[[str], str],
) -> ReplayReport:
    affected_results = [
        result
        for result in results
        if result.phase == "forward"
        and result.status == "ok"
        and result.call.call_id in affected_ids
    ]
    report = ReplayReport(affected_call_ids=set(affected_ids))

    # Undo in reverse completion order, which is the saga-style compensation
    # order for writes that have already taken effect.
    for result in sorted(affected_results, key=lambda r: r.end_time, reverse=True):
        if not result.write_set:
            continue
        undo_result = await registry.undo(result, workspace)
        report.undo_results.append(undo_result)

    # Replay in the predetermined serialization order. Each replay uses the
    # same semantic tool name and arguments, but observes the repaired state.
    for result in sorted(
        affected_results, key=lambda r: (r.call.logical_order, r.call.call_id)
    ):
        replay_call = result.call.replay(next_call_id("replay"))
        replay_result = await registry.execute(replay_call, workspace, phase="replay")
        report.replay_results.append(replay_result)

    return report
