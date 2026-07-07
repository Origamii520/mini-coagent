from __future__ import annotations

from dataclasses import dataclass

from .conflict import Conflict
from .tools import ToolResult
from .workspace import Workspace


@dataclass
class RunSummary:
    workload: str
    mode: str
    elapsed_ms: float
    final_state_hash: str
    matches_serial: bool | None
    conflict_count: int
    undo_count: int
    replay_count: int
    status: str

    def as_row(self) -> list[str]:
        return [
            self.workload,
            self.mode,
            f"{self.elapsed_ms:.2f}",
            self.final_state_hash,
            "-" if self.matches_serial is None else str(self.matches_serial),
            str(self.conflict_count),
            str(self.undo_count),
            str(self.replay_count),
            self.status,
        ]


def summarize_run(
    *,
    workload: str,
    mode: str,
    elapsed_ms: float,
    workspace: Workspace,
    conflicts: list[Conflict],
    logs: list[ToolResult],
    undo_count: int = 0,
    replay_count: int = 0,
    serial_hash: str | None = None,
) -> RunSummary:
    final_hash = workspace.content_hash()
    matches_serial = None if serial_hash is None else final_hash == serial_hash
    failed_tool = any(result.status == "error" for result in logs)
    status = "fail" if failed_tool or matches_serial is False and mode != "uncontrolled" else "pass"
    return RunSummary(
        workload=workload,
        mode=mode,
        elapsed_ms=elapsed_ms,
        final_state_hash=final_hash,
        matches_serial=matches_serial,
        conflict_count=len(conflicts),
        undo_count=undo_count,
        replay_count=replay_count,
        status=status,
    )
