"""Configuration specifically for VFS network connections."""

import importlib.resources
import json
import logging
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from atbcmder.core.config import Config, Singleton, _CONFIG_DIR, xml_to_dict
from atbcmder.core.version_manager import get_current_version

logger = logging.getLogger(__name__)

_VFS_CONFIG_FILE = _CONFIG_DIR / "atbvfs.xml"


class VFSConfig(metaclass=Singleton):
    """Configuration specifically for VFS network connections."""
    _instance = None

    def __init__(self) -> None:
        self._data: dict[str, Any] = {"connections": []}
        self._loaded_mtime_ns: int | None = None
        self._loaded_path: Path | None = None

    def _normalize_connections(self) -> None:
        if not isinstance(self._data, dict):
            self._data = {"connections": []}
            return

        conns = self._data.get("connections")
        if isinstance(conns, list):
            return
        if isinstance(conns, dict) and "Item" in conns:
            items = conns["Item"]
            if isinstance(items, dict):
                self._data["connections"] = [items]
            elif isinstance(items, list):
                self._data["connections"] = items
            else:
                self._data["connections"] = []
        else:
            self._data["connections"] = []

    def load(self, force: bool = False) -> None:
        if _VFS_CONFIG_FILE.exists():
            try:
                mtime_ns = _VFS_CONFIG_FILE.stat().st_mtime_ns
                if not force and self._loaded_path == _VFS_CONFIG_FILE and self._loaded_mtime_ns == mtime_ns:
                    return
                content = _VFS_CONFIG_FILE.read_bytes()
                root = ET.fromstring(content)
                self._data = xml_to_dict(root)
                self._loaded_path = _VFS_CONFIG_FILE
                self._loaded_mtime_ns = mtime_ns
            except Exception:
                self._data = {"connections": []}
                self._loaded_mtime_ns = None
        else:
            self._loaded_mtime_ns = None
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_vfs.xml")
                if hasattr(ref, "exists") and ref.exists():
                    with importlib.resources.as_file(ref) as res_path:
                        if res_path.exists():
                            root = ET.parse(res_path).getroot()
                            self._data = xml_to_dict(root)
            except Exception as e:
                logging.debug("No default_vfs.xml resource loaded: %s", e)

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
                    logger.debug("Legacy VFS connection data is not valid JSON; ignoring", exc_info=True)

        self._normalize_connections()

    def save(self) -> None:
        _VFS_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        out_dict = {"connections": self._data.get("connections", [])}
        Config.write_xml(
            _VFS_CONFIG_FILE,
            out_dict,
            with_meta=False,
            app_version=get_current_version(),
            root_tag="VFSCONFIG",
        )
        try:
            self._loaded_path = _VFS_CONFIG_FILE
            self._loaded_mtime_ns = _VFS_CONFIG_FILE.stat().st_mtime_ns
        except OSError:
            self._loaded_mtime_ns = None

    def get_connections(self) -> list[dict[str, Any]]:
        return self._data.get("connections", [])

    def set_connections(self, conns: list[dict[str, Any]]) -> None:
        self._data["connections"] = conns
