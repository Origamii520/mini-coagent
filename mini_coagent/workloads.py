from __future__ import annotations

import copy
from dataclasses import dataclass

from .agents import ScriptedAgent, ToolCallSpec
from .workspace import Workspace


@dataclass(frozen=True)
class Workload:
    name: str
    description: str
    initial_kv: dict[str, object]
    initial_files: dict[str, str]
    agents: tuple[ScriptedAgent, ...]

    def instantiate(self) -> tuple[Workspace, list[ScriptedAgent]]:
        return (
            Workspace(copy.deepcopy(self.initial_kv), copy.deepcopy(self.initial_files)),
            [agent.clone() for agent in self.agents],
        )


def kv_inventory_workload() -> Workload:
    """Price update races with an order-total computation.

    Serialization order says B's price update happens before A computes the
    order total. The concurrent schedule intentionally lets A read first.
    """

    return Workload(
        name="kv_inventory",
        description="Agent B updates price while Agent A computes order total.",
        initial_kv={"inventory": 3, "price": 100, "order_total": 0},
        initial_files={},
        agents=(
            ScriptedAgent(
                "A",
                [
                    ToolCallSpec(
                        tool_name="kv_compute_total",
                        args={
                            "quantity_key": "inventory",
                            "price_key": "price",
                            "output_key": "order_total",
                        },
                        logical_order=20,
                        delay_ms=0,
                    )
                ],
            ),
            ScriptedAgent(
                "B",
                [
                    ToolCallSpec(
                        tool_name="kv_put",
                        args={"key": "price", "value": 120},
                        logical_order=10,
                        delay_ms=40,
                    )
                ],
            ),
        ),
    )


def file_refactor_workload() -> Workload:
    """README synchronization races with a source-code refactor."""

    return Workload(
        name="file_refactor",
        description="Agent A renames a function while Agent B syncs README from source.",
        initial_kv={},
        initial_files={
            "src/utils.py": "def calculate_total(qty, price):\n    return qty * price\n",
            "src/app.py": (
                "from utils import calculate_total\n\n"
                "def run():\n"
                "    return calculate_total(2, 100)\n"
            ),
            "README.md": "# Mini App\n\nPrimary total function: calculate_total\n",
        },
        agents=(
            ScriptedAgent(
                "A",
                [
                    ToolCallSpec(
                        tool_name="replace_in_file",
                        args={
                            "path": "src/utils.py",
                            "old": "calculate_total",
                            "new": "compute_total",
                        },
                        logical_order=10,
                        delay_ms=40,
                    ),
                    ToolCallSpec(
                        tool_name="replace_in_file",
                        args={
                            "path": "src/app.py",
                            "old": "calculate_total",
                            "new": "compute_total",
                        },
                        logical_order=11,
                        delay_ms=0,
                    ),
                ],
            ),
            ScriptedAgent(
                "B",
                [
                    ToolCallSpec(
                        tool_name="sync_readme_symbol",
                        args={
                            "source_path": "src/utils.py",
                            "readme_path": "README.md",
                        },
                        logical_order=20,
                        delay_ms=0,
                    )
                ],
            ),
        ),
    )


def all_workloads() -> list[Workload]:
    return [kv_inventory_workload(), file_refactor_workload()]


def get_workload(name: str) -> Workload:
    for workload in all_workloads():
        if workload.name == name:
            return workload
    names = ", ".join(workload.name for workload in all_workloads())
    raise KeyError(f"unknown workload {name!r}; choose one of: {names}")
