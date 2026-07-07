from __future__ import annotations

import argparse
import asyncio
import json
from typing import Sequence

from .metrics import summarize_run
from .runtime import run_workload
from .workloads import all_workloads, get_workload


def _print_state(report) -> None:
    print(json.dumps(report.workspace.state_dict(), indent=2, sort_keys=True))


async def _run(args: argparse.Namespace) -> None:
    workload = get_workload(args.workload)
    serial = await run_workload(workload, "serial")
    report = await run_workload(workload, args.mode)
    summary = summarize_run(
        workload=workload.name,
        mode=args.mode,
        elapsed_ms=report.elapsed_ms,
        workspace=report.workspace,
        conflicts=report.conflicts,
        logs=report.logs,
        undo_count=report.undo_count,
        replay_count=report.replay_count,
        serial_hash=serial.workspace.content_hash(),
    )
    print("workload mode elapsed_ms hash matches_serial conflicts undo replay status")
    print(" ".join(summary.as_row()))
    if args.show_state:
        _print_state(report)


async def _list(_: argparse.Namespace) -> None:
    for workload in all_workloads():
        print(f"{workload.name}: {workload.description}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Mini CoAgent demo CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    list_parser = sub.add_parser("list", help="List available workloads")
    list_parser.set_defaults(func=_list)

    run_parser = sub.add_parser("run", help="Run one workload")
    run_parser.add_argument("--workload", default="kv_inventory")
    run_parser.add_argument(
        "--mode", choices=["serial", "uncontrolled", "coagent"], default="coagent"
    )
    run_parser.add_argument("--show-state", action="store_true")
    run_parser.set_defaults(func=_run)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    asyncio.run(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    main()
