import asyncio

from mini_coagent.runtime import run_workload
from mini_coagent.workloads import all_workloads, get_workload


def test_uncontrolled_kv_inventory_does_not_match_serial():
    async def scenario():
        workload = get_workload("kv_inventory")
        serial = await run_workload(workload, "serial")
        uncontrolled = await run_workload(workload, "uncontrolled")
        assert uncontrolled.workspace.content_hash() != serial.workspace.content_hash()
        assert uncontrolled.workspace.state_dict()["kv"]["order_total"] == 300

    asyncio.run(scenario())


def test_at_least_one_uncontrolled_workload_fails():
    async def scenario():
        failures = 0
        for workload in all_workloads():
            serial = await run_workload(workload, "serial")
            uncontrolled = await run_workload(workload, "uncontrolled")
            failures += int(
                uncontrolled.workspace.content_hash() != serial.workspace.content_hash()
            )
        assert failures >= 1

    asyncio.run(scenario())
