import asyncio

from mini_coagent.conflict import affected_call_ids, detect_conflicts
from mini_coagent.runtime import UncontrolledRuntime
from mini_coagent.workloads import get_workload


def test_detects_stale_read_from_lower_order_writer():
    async def scenario():
        workload = get_workload("kv_inventory")
        workspace, agents = workload.instantiate()
        report = await UncontrolledRuntime(
            workspace=workspace, agents=agents, workload_name=workload.name
        ).run()
        conflicts = detect_conflicts(report.logs)
        assert conflicts
        assert any(conflict.resource == "kv:price" for conflict in conflicts)
        affected = affected_call_ids(report.logs, conflicts)
        assert any(
            result.call.call_id in affected
            and result.call.tool_name == "kv_compute_total"
            for result in report.logs
        )

    asyncio.run(scenario())
