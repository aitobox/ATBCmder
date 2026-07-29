"""Configuration specifically for VFS network connections."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from atbcmder.core.config import Singleton, _CONFIG_DIR, xml_to_dict, dict_to_xml, Config

_VFS_CONFIG_FILE = _CONFIG_DIR / "atbvfs.xml"


class VFSConfig(metaclass=Singleton):
    """Configuration specifically for VFS network connections."""
    _instance = None

    def __init__(self) -> None:
        self._data: dict[str, Any] = {"connections": []}

    def load(self) -> None:
        if _VFS_CONFIG_FILE.exists():
            try:
                content = _VFS_CONFIG_FILE.read_bytes()
                root = ET.fromstring(content)
                self._data = xml_to_dict(root)
                if not isinstance(self._data, dict):
                    self._data = {"connections": []}

                # Ensure connections is a list
                if "connections" not in self._data:
                    self._data["connections"] = []
                elif isinstance(self._data["connections"], dict) and "Item" in self._data["connections"]:
                    items = self._data["connections"]["Item"]
                    if isinstance(items, dict):
                        self._data["connections"] = [items]
                    elif isinstance(items, list):
                        self._data["connections"] = items
                    else:
                        self._data["connections"] = []
                elif isinstance(self._data["connections"], list):
                    pass
                else:
                    self._data["connections"] = []
            except Exception:
                self._data = {"connections": []}
        else:
            # Migration from atbcmder.xml
            main_cfg = Config()
            legacy_str = main_cfg.get("network", "connections", default="")
            if legacy_str and legacy_str != "[]":
                try:
                    legacy_data = json.loads(legacy_str)
                    if isinstance(legacy_data, list):
                        self._data["connections"] = legacy_data
                        main_cfg.set("network", "connections", [])
                        main_cfg.save()
                        self.save()
                except Exception:
                    pass

    def save(self) -> None:
        _VFS_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        out_dict = {"connections": self._data.get("connections", [])}
        root_elem = dict_to_xml(out_dict, "VFSCONFIG")
        xml_bytes = ET.tostring(root_elem, encoding="utf-8")
        _VFS_CONFIG_FILE.write_bytes(xml_bytes)

    def get_connections(self) -> list[dict[str, Any]]:
        return self._data.get("connections", [])

    def set_connections(self, conns: list[dict[str, Any]]) -> None:
        self._data["connections"] = conns
