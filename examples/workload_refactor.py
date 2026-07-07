from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mini_coagent.runtime import run_workload
from mini_coagent.workloads import get_workload


async def main() -> None:
    report = await run_workload(get_workload("file_refactor"), "coagent")
    print(json.dumps(report.workspace.state_dict(), indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
