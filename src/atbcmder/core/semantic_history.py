from __future__ import annotations

import os
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from defusedxml import DefusedXmlException
import defusedxml.ElementTree as defused_ET

from .config import config_directory, ensure_config_directory


HISTORY_FILENAME = "semantic-command-history.xml"
MAX_HISTORY_BYTES = 5 * 1024 * 1024
_HISTORY_LOCK = threading.RLock()


@dataclass(frozen=True, slots=True)
class SemanticHistoryEntry:
    command: str
    executed_at: str


class SemanticCommandHistory:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_directory() / HISTORY_FILENAME)

    def entries(self, limit: int | None = None) -> list[SemanticHistoryEntry]:
        with _HISTORY_LOCK:
            try:
                if not self.path.exists() or self.path.stat().st_size > MAX_HISTORY_BYTES:
                    return []
                content = self.path.read_bytes()
                if b"<!DOCTYPE" in content.upper() or b"<!ENTITY" in content.upper():
                    return []
                root = defused_ET.fromstring(content)
            except (OSError, ET.ParseError, DefusedXmlException):
                return []

        if root.tag != "SemanticCommandHistory":
            return []
        records = [
            SemanticHistoryEntry(
                command=command,
                executed_at=node.get("ExecutedAt", ""),
            )
            for node in root.findall("Command")
            if (command := node.get("Text", "").strip())
        ]
        return records[:max(0, limit)] if limit is not None else records

    def record(
        self,
        command: str,
        limit: int,
        *,
        executed_at: datetime | None = None,
    ) -> bool:
        normalized = command.strip()
        if not normalized:
            return False
        maximum = max(1, int(limit))
        timestamp = (executed_at or datetime.now().astimezone()).isoformat(
            timespec="seconds"
        )
        records = [SemanticHistoryEntry(normalized, timestamp), *self.entries()]
        return self._write(records[:maximum])

    def _write(self, records: list[SemanticHistoryEntry]) -> bool:
        root = ET.Element("SemanticCommandHistory", {"SchemaVersion": "1"})
        for record in records:
            ET.SubElement(
                root,
                "Command",
                {"Text": record.command, "ExecutedAt": record.executed_at},
            )
        with _HISTORY_LOCK:
            try:
                if self.path.parent == config_directory():
                    ensure_config_directory()
                else:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix(self.path.suffix + ".tmp")
                ET.ElementTree(root).write(
                    temporary, encoding="utf-8", xml_declaration=True
                )
                os.replace(temporary, self.path)
            except OSError:
                return False
        return True
