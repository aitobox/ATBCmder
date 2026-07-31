"""IPC protocol definition for subprocess worker communication."""
from __future__ import annotations

import json
from enum import Enum
from typing import Any, Tuple


class IPCMessageType(str, Enum):
    COMMAND = "command"
    EVENT = "event"
    LOG = "log"


def serialize_ipc_message(msg_type: IPCMessageType | str, payload: dict[str, Any]) -> str:
    type_str = msg_type.value if isinstance(msg_type, IPCMessageType) else str(msg_type)
    doc = {"type": type_str, "payload": payload}
    return json.dumps(doc, ensure_ascii=False) + "\n"


def deserialize_ipc_message(raw_line: str) -> Tuple[IPCMessageType, dict[str, Any]]:
    raw_line = raw_line.strip()
    if not raw_line:
        raise ValueError("Empty IPC message line")
    doc = json.loads(raw_line)
    msg_type = IPCMessageType(doc.get("type", "event"))
    payload = doc.get("payload", {})
    return msg_type, payload
