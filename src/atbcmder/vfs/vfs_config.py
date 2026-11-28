"""Configuration specifically for VFS network connections."""

from __future__ import annotations

import importlib.resources
import json
import logging
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import defusedxml.ElementTree as defused_ET

from atbcmder.core.config import Config, Singleton, _CONFIG_DIR, xml_to_dict
from atbcmder.core.version_manager import get_current_version

logger = logging.getLogger(__name__)

_VFS_CONFIG_FILE = _CONFIG_DIR / "atbvfs.xml"

_STR_FIELDS: dict[str, str] = {
    "label": "",
    "scheme": "",
    "host": "",
    "user": "",
    "password": "",
    "remote_path": "/",
    "encoding": "utf-8",
    "private_key": "",
    "custom_client_id": "",
    "custom_client_secret": "",
}
_INT_FIELDS: dict[str, int] = {
    "port": 0,
    "timeout": 30,
}
_BOOL_FIELDS: dict[str, bool] = {
    "save_password": False,
    "passive_mode": True,
    "verify_ssl": True,
}


def _coerce_bool(val: Any, default: bool) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        s = val.strip().lower()
        if s in ("true", "1", "yes"):
            return True
        if s in ("false", "0", "no"):
            return False
        return default
    return default


def _coerce_int(val: Any, default: int, *, min_val: int = 0, max_val: int | None = None) -> int:
    if val is None or isinstance(val, bool) or val == "":
        return default
    try:
        parsed = int(val)
    except (ValueError, TypeError):
        return default
    if parsed < min_val:
        return default
    if max_val is not None and parsed > max_val:
        return default
    return parsed


def coerce_connection_dict(item: dict[str, Any], *, fill_defaults: bool = False) -> dict[str, Any]:
    """Coerce connection fields to their expected schema types without losing numeric strings."""
    coerced: dict[str, Any] = {}
    keys_to_process = set(item.keys())
    if fill_defaults:
        keys_to_process.update(_STR_FIELDS.keys())
        keys_to_process.update(_INT_FIELDS.keys())
        keys_to_process.update(_BOOL_FIELDS.keys())

    for key in keys_to_process:
        present = key in item
        val = item.get(key)
        if key in _STR_FIELDS:
            default = _STR_FIELDS[key]
            if val is None:
                coerced[key] = default
            elif isinstance(val, str):
                coerced[key] = val
            else:
                coerced[key] = str(val)
        elif key in _INT_FIELDS:
            default = _INT_FIELDS[key]
            if not present:
                coerced[key] = default
            elif key == "port":
                coerced[key] = _coerce_int(val, default, min_val=0, max_val=65535)
            else:
                coerced[key] = _coerce_int(val, default, min_val=1)
        elif key in _BOOL_FIELDS:
            default = _BOOL_FIELDS[key]
            coerced[key] = _coerce_bool(val, default) if present else default
        elif present:
            coerced[key] = val

    return coerced


def _parse_connections_from_xml(root: ET.Element) -> list[dict[str, Any]]:
    """Parse connection records from XML preserving exact string attributes."""
    conns_elem = root.find("connections")
    if conns_elem is None:
        return []
    if len(conns_elem) == 0:
        raw_val = conns_elem.attrib.get("Value", "")
        if raw_val:
            raise ValueError(f"Expected <connections> container, got scalar Value={raw_val!r}")
        return []

    parsed: list[dict[str, Any]] = []
    for item_elem in conns_elem:
        if len(item_elem) == 0 and item_elem.attrib:
            if "Key" in item_elem.attrib and "Value" in item_elem.attrib and len(item_elem.attrib) == 2:
                continue
            raw: dict[str, Any] = dict(item_elem.attrib)
        else:
            raw = {}
            for field_elem in item_elem:
                key = field_elem.attrib.get("Key") or field_elem.tag
                if "Value" in field_elem.attrib:
                    raw[key] = field_elem.attrib["Value"]
                elif len(field_elem) == 0:
                    raw[key] = field_elem.text or ""
                else:
                    raw[key] = xml_to_dict(field_elem)
        if raw:
            parsed.append(coerce_connection_dict(raw))
    return parsed


class VFSConfig(metaclass=Singleton):
    """Configuration specifically for VFS network connections."""
    _instance = None

    def __init__(self) -> None:
        self._data: dict[str, Any] = {"connections": []}
        self._loaded_mtime_ns: int | None = None
        self._loaded_path: Path | None = None
        self._load_failed: bool = False
        self._load_error: str = ""
        self._lock = threading.RLock()

    @property
    def load_failed(self) -> bool:
        """True if the last load from disk failed due to read or XML parse error."""
        return self._load_failed

    @property
    def load_error(self) -> str:
        """Human-readable reason for the last load failure, if any."""
        return self._load_error

    def _normalize_connections(self) -> None:
        if not isinstance(self._data, dict):
            self._data = {"connections": []}
            return

        conns = self._data.get("connections")
        if isinstance(conns, list):
            raw_list = conns
        elif isinstance(conns, dict) and "Item" in conns:
            items = conns["Item"]
            if isinstance(items, dict):
                raw_list = [items]
            elif isinstance(items, list):
                raw_list = items
            else:
                raw_list = []
        else:
            raw_list = []

        self._data["connections"] = [
            coerce_connection_dict(item) for item in raw_list if isinstance(item, dict)
        ]

    def load(self, force: bool = False) -> None:
        with self._lock:
            if _VFS_CONFIG_FILE.exists():
                try:
                    mtime_ns = _VFS_CONFIG_FILE.stat().st_mtime_ns
                    if not force and self._loaded_path == _VFS_CONFIG_FILE and self._loaded_mtime_ns == mtime_ns:
                        return
                    content = _VFS_CONFIG_FILE.read_bytes()
                    root = defused_ET.fromstring(content)
                    self._data = {"connections": _parse_connections_from_xml(root)}
                    self._loaded_path = _VFS_CONFIG_FILE
                    self._loaded_mtime_ns = mtime_ns
                    self._load_failed = False
                    self._load_error = ""
                except Exception as ex:
                    logger.error("Failed to load VFS config %s: %s", _VFS_CONFIG_FILE, ex)
                    self._data = {"connections": []}
                    self._loaded_path = None
                    self._loaded_mtime_ns = None
                    self._load_failed = True
                    self._load_error = str(ex)
            else:
                self._loaded_path = None
                self._loaded_mtime_ns = None
                self._load_failed = False
                self._load_error = ""
                try:
                    ref = importlib.resources.files("atbcmder.resources").joinpath("default_vfs.xml")
                    if hasattr(ref, "exists") and ref.exists():
                        with importlib.resources.as_file(ref) as res_path:
                            if res_path.exists():
                                root = defused_ET.parse(res_path).getroot()
                                self._data = {"connections": _parse_connections_from_xml(root)}
                except Exception as e:  # the bundled defaults are optional
                    logger.debug("No default_vfs.xml resource loaded: %s", e)

                # Migration from atbcmder.xml
                main_cfg = Config()
                legacy_str = main_cfg.get("network", "connections", default="")
                if legacy_str and legacy_str != "[]":
                    try:
                        legacy_data = json.loads(legacy_str)
                        if isinstance(legacy_data, list):
                            self._data["connections"] = legacy_data
                            self._normalize_connections()
                            main_cfg.set("network", "connections", [])
                            main_cfg.save()
                            self.save()
                    except Exception:
                        logger.warning("Legacy VFS connection data is not valid JSON; ignoring", exc_info=True)

            self._normalize_connections()

    def save(self) -> None:
        with self._lock:
            if self._load_failed:
                logger.error(
                    "Refusing to overwrite %s after load failure (%s); preserving file on disk",
                    _VFS_CONFIG_FILE,
                    self._load_error,
                )
                return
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
        with self._lock:
            return list(self._data.get("connections", []))

    def set_connections(self, conns: list[dict[str, Any]]) -> None:
        with self._lock:
            self._data["connections"] = [
                coerce_connection_dict(c) for c in conns if isinstance(c, dict)
            ]
