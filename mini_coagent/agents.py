from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from .runtime import BaseRuntime


@dataclass(frozen=True)
class ToolCallSpec:
    tool_name: str
    args: dict[str, Any]
    logical_order: int
    delay_ms: int = 0

    def clone(self) -> "ToolCallSpec":
        return ToolCallSpec(
            tool_name=self.tool_name,
            args=copy.deepcopy(self.args),
            logical_order=self.logical_order,
            delay_ms=self.delay_ms,
        )


@dataclass
class ScriptedAgent:
    agent_id: str
    calls: list[ToolCallSpec] = field(default_factory=list)

    def clone(self) -> "ScriptedAgent":
        return ScriptedAgent(
            agent_id=self.agent_id,
            calls=[call.clone() for call in self.calls],
        )

    async def run(self, runtime: "BaseRuntime", *, respect_delay: bool = True) -> None:
        for spec in self.calls:
            if respect_delay and spec.delay_ms > 0:
                await asyncio.sleep(spec.delay_ms / 1000.0)
            await runtime.execute_spec(self.agent_id, spec)
