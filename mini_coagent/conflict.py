from __future__ import annotations

from dataclasses import dataclass

from .tools import ToolResult


@dataclass(frozen=True)
class Conflict:
    writer_call_id: str
    reader_call_id: str
    resource: str
    writer_order: int
    reader_order: int
    read_version: int
    writer_after_version: int


def successful_forward_results(results: list[ToolResult]) -> list[ToolResult]:
    return [r for r in results if r.status == "ok" and r.phase == "forward"]


def detect_conflicts(results: list[ToolResult]) -> list[Conflict]:
    """Detect stale reads against the fixed logical serialization order.

    If an earlier logical-order call writes resource X to version v2, but a
    later logical-order call previously read X at version v1 < v2, the reader
    has made progress from a stale premise and must be repaired.
    """

    forward = successful_forward_results(results)
    writers = [r for r in forward if r.write_set]
    readers = [r for r in forward if r.read_set]
    conflicts: list[Conflict] = []
    seen: set[tuple[str, str, str]] = set()
    for reader in readers:
        for writer in writers:
            if writer.call.logical_order >= reader.call.logical_order:
                continue
            overlapping = writer.write_set.intersection(reader.read_set)
            for resource in sorted(overlapping):
                after = writer.after_snapshot.get(resource, {})
                writer_version = int(after.get("version", 0))
                read_version = int(reader.read_set[resource])
                if read_version < writer_version:
                    key = (writer.call.call_id, reader.call.call_id, resource)
                    if key in seen:
                        continue
                    seen.add(key)
                    conflicts.append(
                        Conflict(
                            writer_call_id=writer.call.call_id,
                            reader_call_id=reader.call.call_id,
                            resource=resource,
                            writer_order=writer.call.logical_order,
                            reader_order=reader.call.logical_order,
                            read_version=read_version,
                            writer_after_version=writer_version,
                        )
                    )
    return conflicts


def affected_call_ids(
    results: list[ToolResult], conflicts: list[Conflict]
) -> set[str]:
    """Return stale readers and later calls depending on their writes."""

    forward = successful_forward_results(results)
    by_id = {result.call.call_id: result for result in forward}
    affected = {conflict.reader_call_id for conflict in conflicts}
    changed = True
    while changed:
        changed = False
        for candidate in forward:
            if candidate.call.call_id in affected:
                continue
            candidate_footprint = set(candidate.read_set).union(candidate.write_set)
            for affected_id in list(affected):
                source = by_id.get(affected_id)
                if source is None or not source.write_set:
                    continue
                if candidate.call.logical_order <= source.call.logical_order:
                    continue
                if source.write_set.intersection(candidate_footprint):
                    affected.add(candidate.call.call_id)
                    changed = True
                    break
    return affected
