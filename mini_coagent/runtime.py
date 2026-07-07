from __future__ import annotations

import asyncio
import itertools
import time
from dataclasses import dataclass, field
from typing import Literal

from .agents import ScriptedAgent, ToolCallSpec
from .conflict import Conflict, affected_call_ids, detect_conflicts
from .replay import ReplayReport, undo_and_replay
from .tools import ToolCall, ToolRegistry, ToolResult, register_default_tools
from .workspace import Workspace
from .workloads import Workload

Mode = Literal["serial", "uncontrolled", "coagent"]


@dataclass
class RuntimeReport:
    mode: str
    workload_name: str
    workspace: Workspace
    logs: list[ToolResult]
    elapsed_ms: float
    conflicts: list[Conflict] = field(default_factory=list)
    affected_call_ids: set[str] = field(default_factory=set)
    undo_count: int = 0
    replay_count: int = 0


class BaseRuntime:
    def __init__(
        self,
        *,
        workspace: Workspace,
        agents: list[ScriptedAgent],
        workload_name: str,
        registry: ToolRegistry | None = None,
        mode: str,
    ) -> None:
        self.workspace = workspace
        self.agents = agents
        self.workload_name = workload_name
        self.registry = registry or register_default_tools()
        self.mode = mode
        self.logs: list[ToolResult] = []
        self._call_counter = itertools.count(1)
        self._log_lock = asyncio.Lock()

    def next_call_id(self, prefix: str = "call") -> str:
        return f"{prefix}:{next(self._call_counter):04d}"

    async def execute_spec(self, agent_id: str, spec: ToolCallSpec) -> ToolResult:
        call = ToolCall(
            call_id=self.next_call_id("call"),
            agent_id=agent_id,
            logical_order=spec.logical_order,
            tool_name=spec.tool_name,
            args=spec.args,
        )
        result = await self.registry.execute(call, self.workspace, phase="forward")
        async with self._log_lock:
            self.logs.append(result)
        return result

    def _report(self, start: float) -> RuntimeReport:
        return RuntimeReport(
            mode=self.mode,
            workload_name=self.workload_name,
            workspace=self.workspace,
            logs=list(self.logs),
            elapsed_ms=(time.perf_counter() - start) * 1000.0,
        )


class SerialRuntime(BaseRuntime):
    def __init__(
        self,
        *,
        workspace: Workspace,
        agents: list[ScriptedAgent],
        workload_name: str,
        registry: ToolRegistry | None = None,
    ) -> None:
        super().__init__(
            workspace=workspace,
            agents=agents,
            workload_name=workload_name,
            registry=registry,
            mode="serial",
        )

    async def run(self) -> RuntimeReport:
        start = time.perf_counter()
        ordered_specs: list[tuple[str, ToolCallSpec]] = []
        for agent in self.agents:
            for spec in agent.calls:
                ordered_specs.append((agent.agent_id, spec))
        ordered_specs.sort(key=lambda item: (item[1].logical_order, item[0]))
        for agent_id, spec in ordered_specs:
            await self.execute_spec(agent_id, spec)
        return self._report(start)


class UncontrolledRuntime(BaseRuntime):
    def __init__(
        self,
        *,
        workspace: Workspace,
        agents: list[ScriptedAgent],
        workload_name: str,
        registry: ToolRegistry | None = None,
    ) -> None:
        super().__init__(
            workspace=workspace,
            agents=agents,
            workload_name=workload_name,
            registry=registry,
            mode="uncontrolled",
        )

    async def run(self) -> RuntimeReport:
        start = time.perf_counter()
        await asyncio.gather(
            *(agent.run(self, respect_delay=True) for agent in self.agents)
        )
        return self._report(start)


class CoAgentRuntime(UncontrolledRuntime):
    def __init__(
        self,
        *,
        workspace: Workspace,
        agents: list[ScriptedAgent],
        workload_name: str,
        registry: ToolRegistry | None = None,
    ) -> None:
        BaseRuntime.__init__(
            self,
            workspace=workspace,
            agents=agents,
            workload_name=workload_name,
            registry=registry,
            mode="coagent",
        )

    async def run(self) -> RuntimeReport:
        start = time.perf_counter()
        await asyncio.gather(
            *(agent.run(self, respect_delay=True) for agent in self.agents)
        )
        conflicts = detect_conflicts(self.logs)
        affected = affected_call_ids(self.logs, conflicts)
        replay_report = ReplayReport(affected_call_ids=affected)
        if affected:
            replay_report = await undo_and_replay(
                workspace=self.workspace,
                registry=self.registry,
                results=self.logs,
                affected_ids=affected,
                next_call_id=self.next_call_id,
            )
            async with self._log_lock:
                self.logs.extend(replay_report.undo_results)
                self.logs.extend(replay_report.replay_results)
        report = self._report(start)
        report.conflicts = conflicts
        report.affected_call_ids = affected
        report.undo_count = replay_report.undo_count
        report.replay_count = replay_report.replay_count
        return report


async def run_workload(workload: Workload, mode: Mode) -> RuntimeReport:
    workspace, agents = workload.instantiate()
    if mode == "serial":
        return await SerialRuntime(
            workspace=workspace, agents=agents, workload_name=workload.name
        ).run()
    if mode == "uncontrolled":
        return await UncontrolledRuntime(
            workspace=workspace, agents=agents, workload_name=workload.name
        ).run()
    if mode == "coagent":
        return await CoAgentRuntime(
            workspace=workspace, agents=agents, workload_name=workload.name
        ).run()
    raise ValueError(f"unknown runtime mode {mode!r}")
