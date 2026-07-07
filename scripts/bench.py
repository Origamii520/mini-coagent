from __future__ import annotations

import asyncio
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mini_coagent.metrics import RunSummary, summarize_run
from mini_coagent.runtime import run_workload
from mini_coagent.workloads import all_workloads


HEADERS = [
    "workload",
    "mode",
    "elapsed_ms",
    "final_state_hash",
    "matches_serial",
    "conflict_count",
    "undo_count",
    "replay_count",
    "status",
]


def print_table(rows: list[RunSummary]) -> None:
    table = [HEADERS] + [row.as_row() for row in rows]
    widths = [max(len(line[i]) for line in table) for i in range(len(HEADERS))]
    for idx, line in enumerate(table):
        print("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(line)))
        if idx == 0:
            print("  ".join("-" * width for width in widths))


async def collect_summaries() -> list[RunSummary]:
    summaries: list[RunSummary] = []
    for workload in all_workloads():
        serial = await run_workload(workload, "serial")
        serial_hash = serial.workspace.content_hash()
        summaries.append(
            summarize_run(
                workload=workload.name,
                mode="serial",
                elapsed_ms=serial.elapsed_ms,
                workspace=serial.workspace,
                conflicts=serial.conflicts,
                logs=serial.logs,
                serial_hash=serial_hash,
            )
        )
        for mode in ("uncontrolled", "coagent"):
            report = await run_workload(workload, mode)  # type: ignore[arg-type]
            summaries.append(
                summarize_run(
                    workload=workload.name,
                    mode=mode,
                    elapsed_ms=report.elapsed_ms,
                    workspace=report.workspace,
                    conflicts=report.conflicts,
                    logs=report.logs,
                    undo_count=report.undo_count,
                    replay_count=report.replay_count,
                    serial_hash=serial_hash,
                )
            )
    return summaries


def write_csv(rows: list[RunSummary], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        for row in rows:
            writer.writerow(row.as_row())


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run Mini CoAgent benchmarks")
    parser.add_argument(
        "--csv",
        type=Path,
        default=None,
        help="Optional path to write benchmark results as CSV.",
    )
    args = parser.parse_args()

    summaries = await collect_summaries()
    print_table(summaries)
    if args.csv is not None:
        write_csv(summaries, args.csv)
        print(f"\nwrote CSV: {args.csv}")

    uncontrolled_failures = [
        row for row in summaries if row.mode == "uncontrolled" and not row.matches_serial
    ]
    coagent_failures = [
        row for row in summaries if row.mode == "coagent" and not row.matches_serial
    ]
    if not uncontrolled_failures:
        raise SystemExit("expected at least one uncontrolled workload to fail")
    if coagent_failures:
        raise SystemExit("coagent failed to match serial on at least one workload")


if __name__ == "__main__":
    asyncio.run(main())
