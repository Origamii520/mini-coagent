import asyncio

from mini_coagent.runtime import run_workload
from mini_coagent.workloads import all_workloads


def test_coagent_matches_serial_for_all_workloads():
    async def scenario():
        for workload in all_workloads():
            serial = await run_workload(workload, "serial")
            coagent = await run_workload(workload, "coagent")
            assert coagent.workspace.content_hash() == serial.workspace.content_hash()
            assert coagent.conflicts
            assert coagent.undo_count >= 1
            assert coagent.replay_count >= 1

    asyncio.run(scenario())
