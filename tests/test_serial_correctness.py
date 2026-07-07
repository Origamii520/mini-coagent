import asyncio

from mini_coagent.runtime import run_workload
from mini_coagent.workloads import all_workloads, get_workload


def test_serial_kv_inventory_expected_state():
    async def scenario():
        report = await run_workload(get_workload("kv_inventory"), "serial")
        state = report.workspace.state_dict()
        assert state["kv"]["price"] == 120
        assert state["kv"]["order_total"] == 360

    asyncio.run(scenario())


def test_serial_file_refactor_expected_state():
    async def scenario():
        report = await run_workload(get_workload("file_refactor"), "serial")
        files = report.workspace.state_dict()["files"]
        assert "def compute_total" in files["src/utils.py"]
        assert "compute_total" in files["src/app.py"]
        assert "Primary total function: compute_total" in files["README.md"]

    asyncio.run(scenario())


def test_all_serial_workloads_have_no_tool_errors():
    async def scenario():
        for workload in all_workloads():
            report = await run_workload(workload, "serial")
            assert all(result.status == "ok" for result in report.logs)

    asyncio.run(scenario())
