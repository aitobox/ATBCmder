"""Typed queries and bounded streaming records for recent-change searches."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True, slots=True)
class RecentQuery:
    root: str
    since: datetime
    until: datetime
    include_files: bool = True
    include_folders: bool = True
    min_file_bytes: int = 0

    def arguments(self) -> list[str]:
        """Validate before starting a process; pass paths without shell parsing."""
        if (not os.path.isabs(self.root) or self.since.tzinfo is None
                or self.until.tzinfo is None or self.since > self.until
                or not (self.include_files or self.include_folders)
                or type(self.min_file_bytes) is not int or not 0 <= self.min_file_bytes < 2**63):
            raise ValueError("invalid recent query")
        arguments = [
            "recent", "--path", self.root,
            "--since", self.since.astimezone(timezone.utc).isoformat(),
            "--until", self.until.astimezone(timezone.utc).isoformat(),
            f"--files={str(self.include_files).lower()}",
            f"--folders={str(self.include_folders).lower()}", "--json",
        ]
        if self.min_file_bytes:
            arguments.append(f"--min-file-bytes={self.min_file_bytes}")
        return arguments


@dataclass(frozen=True, slots=True)
class RecentEntry:
    path: str
    is_dir: bool
    disk_bytes: int | None
    matched_time: datetime
    scan_status: str = "complete"

    @classmethod
    def from_json(cls, data: Any) -> RecentEntry:
        """Reject malformed records rather than presenting misleading zero sizes."""
        if not isinstance(data, dict):
            raise ValueError("invalid recent entry")
        path, size, is_dir = data.get("path"), data.get("disk_bytes"), data.get("is_dir")
        pending = data.get("size_pending", False)
        if (not isinstance(path, str) or not os.path.isabs(path)
                or type(size) is not int or size < 0 or type(is_dir) is not bool
                or type(pending) is not bool or (pending and not is_dir)):
            raise ValueError("invalid recent entry fields")
        stamp = datetime.fromisoformat(str(data.get("matched_time", "")).replace("Z", "+00:00"))
        state = data.get("scan_status", "complete")
        if stamp.tzinfo is None or state not in ("complete", "partial", "unavailable"):
            raise ValueError("invalid recent time or coverage")
        return cls(path, is_dir, None if pending else size, stamp, state)


@dataclass(frozen=True, slots=True)
class RecentSummary:
    scanned: int = 0
    files: int = 0
    folders: int = 0
    skipped: int = 0
    error_count: int = 0
    cancelled: bool = False
    scan_status: str = "complete"
    error_code: str = ""

    @classmethod
    def from_json(cls, data: Any) -> RecentSummary:
        if not isinstance(data, dict):
            raise ValueError("invalid recent summary")
        counts = [data.get(key, 0) for key in ("scanned", "files", "folders", "skipped", "error_count")]
        if any(type(value) is not int or value < 0 for value in counts):
            raise ValueError("invalid recent counts")
        state = data.get("scan_status", "complete")
        if state not in ("complete", "partial", "unavailable"):
            raise ValueError("invalid recent coverage")
        return cls(*counts, bool(data.get("cancelled", False)), state, str(data.get("error_code", "")))
