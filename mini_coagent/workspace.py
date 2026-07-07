from __future__ import annotations

import asyncio
import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Iterable


def kv_resource(key: str) -> str:
    return f"kv:{key}"


def file_resource(path: str) -> str:
    normalized = path.replace("\\", "/").strip("/")
    return f"file:{normalized}"


@dataclass(frozen=True)
class ResourceSnapshot:
    exists: bool
    value: Any
    version: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "exists": self.exists,
            "value": copy.deepcopy(self.value),
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ResourceSnapshot":
        return cls(
            exists=bool(data["exists"]),
            value=copy.deepcopy(data.get("value")),
            version=int(data.get("version", 0)),
        )


class Workspace:
    """Shared KV and file workspace with per-resource versions.

    Versions are intentionally simple: every write increments the version of
    the touched resource. Undo restores the previous value but still advances
    the version, leaving an auditable history instead of pretending time went
    backward.
    """

    def __init__(
        self,
        initial_kv: dict[str, Any] | None = None,
        initial_files: dict[str, str] | None = None,
    ) -> None:
        self._kv: dict[str, Any] = copy.deepcopy(initial_kv or {})
        self._kv_versions: dict[str, int] = {key: 1 for key in self._kv}
        self._files: dict[str, str] = {
            self._normalize_path(path): content
            for path, content in copy.deepcopy(initial_files or {}).items()
        }
        self._file_versions: dict[str, int] = {path: 1 for path in self._files}
        self.audit_log: list[dict[str, Any]] = []
        self._lock = asyncio.Lock()

    @staticmethod
    def _normalize_path(path: str) -> str:
        return path.replace("\\", "/").strip("/")

    async def kv_get(self, key: str) -> tuple[Any, int]:
        async with self._lock:
            return copy.deepcopy(self._kv.get(key)), self._kv_versions.get(key, 0)

    async def kv_put(self, key: str, value: Any, *, reason: str = "write") -> int:
        async with self._lock:
            version = self._kv_versions.get(key, 0) + 1
            self._kv[key] = copy.deepcopy(value)
            self._kv_versions[key] = version
            self.audit_log.append(
                {"op": reason, "resource": kv_resource(key), "version": version}
            )
            return version

    async def kv_delete(self, key: str, *, reason: str = "delete") -> int:
        async with self._lock:
            version = self._kv_versions.get(key, 0) + 1
            self._kv.pop(key, None)
            self._kv_versions[key] = version
            self.audit_log.append(
                {"op": reason, "resource": kv_resource(key), "version": version}
            )
            return version

    async def file_read(self, path: str) -> tuple[str, int]:
        normalized = self._normalize_path(path)
        async with self._lock:
            return self._files.get(normalized, ""), self._file_versions.get(normalized, 0)

    async def file_write(
        self, path: str, content: str, *, reason: str = "write"
    ) -> int:
        normalized = self._normalize_path(path)
        async with self._lock:
            version = self._file_versions.get(normalized, 0) + 1
            self._files[normalized] = content
            self._file_versions[normalized] = version
            self.audit_log.append(
                {
                    "op": reason,
                    "resource": file_resource(normalized),
                    "version": version,
                }
            )
            return version

    async def file_delete(self, path: str, *, reason: str = "delete") -> int:
        normalized = self._normalize_path(path)
        async with self._lock:
            version = self._file_versions.get(normalized, 0) + 1
            self._files.pop(normalized, None)
            self._file_versions[normalized] = version
            self.audit_log.append(
                {
                    "op": reason,
                    "resource": file_resource(normalized),
                    "version": version,
                }
            )
            return version

    async def snapshot_resource(self, resource: str) -> ResourceSnapshot:
        async with self._lock:
            return self._snapshot_resource_unlocked(resource)

    async def snapshot_resources(
        self, resources: Iterable[str]
    ) -> dict[str, dict[str, Any]]:
        async with self._lock:
            return {
                resource: self._snapshot_resource_unlocked(resource).to_dict()
                for resource in sorted(set(resources))
            }

    def _snapshot_resource_unlocked(self, resource: str) -> ResourceSnapshot:
        kind, name = self._split_resource(resource)
        if kind == "kv":
            exists = name in self._kv
            return ResourceSnapshot(
                exists=exists,
                value=copy.deepcopy(self._kv.get(name)),
                version=self._kv_versions.get(name, 0),
            )
        if kind == "file":
            path = self._normalize_path(name)
            exists = path in self._files
            return ResourceSnapshot(
                exists=exists,
                value=self._files.get(path, ""),
                version=self._file_versions.get(path, 0),
            )
        raise ValueError(f"unknown resource kind in {resource!r}")

    async def restore_resource(
        self,
        resource: str,
        snapshot: dict[str, Any] | ResourceSnapshot,
        *,
        reason: str = "undo",
    ) -> int:
        snap = (
            snapshot
            if isinstance(snapshot, ResourceSnapshot)
            else ResourceSnapshot.from_dict(snapshot)
        )
        kind, name = self._split_resource(resource)
        async with self._lock:
            if kind == "kv":
                version = self._kv_versions.get(name, 0) + 1
                if snap.exists:
                    self._kv[name] = copy.deepcopy(snap.value)
                else:
                    self._kv.pop(name, None)
                self._kv_versions[name] = version
            elif kind == "file":
                path = self._normalize_path(name)
                version = self._file_versions.get(path, 0) + 1
                if snap.exists:
                    self._files[path] = str(snap.value)
                else:
                    self._files.pop(path, None)
                self._file_versions[path] = version
            else:
                raise ValueError(f"unknown resource kind in {resource!r}")
            self.audit_log.append({"op": reason, "resource": resource, "version": version})
            return version

    async def restore_many(
        self, snapshots: dict[str, dict[str, Any]], *, reason: str = "undo"
    ) -> set[str]:
        touched: set[str] = set()
        for resource, snapshot in snapshots.items():
            await self.restore_resource(resource, snapshot, reason=reason)
            touched.add(resource)
        return touched

    @staticmethod
    def _split_resource(resource: str) -> tuple[str, str]:
        if ":" not in resource:
            raise ValueError(f"resource must be kind:name, got {resource!r}")
        kind, name = resource.split(":", 1)
        return kind, name

    def state_dict(self, *, include_versions: bool = False) -> dict[str, Any]:
        kv = copy.deepcopy(self._kv)
        files = copy.deepcopy(self._files)
        if not include_versions:
            return {"kv": kv, "files": files}
        return {
            "kv": kv,
            "kv_versions": copy.deepcopy(self._kv_versions),
            "files": files,
            "file_versions": copy.deepcopy(self._file_versions),
        }

    def content_hash(self) -> str:
        payload = json.dumps(self.state_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def clone(self) -> "Workspace":
        return Workspace(initial_kv=self._kv, initial_files=self._files)
