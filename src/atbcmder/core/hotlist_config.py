"""
Directory Hotlist configuration management singleton.
Stores and retrieves hotlist settings from atbhotlist.xml.
"""
from __future__ import annotations

import importlib.resources
import logging
import os
from pathlib import Path
from typing import Any

import defusedxml.ElementTree as ET

from .config import Config, _deep_copy, _deep_merge, coerce_types, config_directory, xml_to_dict
from .version_manager import get_current_version


DEFAULT_HOTLIST: dict[str, Any] = {
    "items": [
        {"name": "Users", "path": "/Users/"},
        {"name": "Applications", "path": "/Applications"},
    ],
    "add_target": False,
    "full_expand": False,
    "show_path_in_popup": False,
    "show_only_valid_env": True,
    "insert_position": "smart",
    "filename_style": "absolute",
    "path_relative_to": "%COMMANDER_PATH%",
}


class HotlistConfig:
    """Singleton managing <config_dir>/atbhotlist.xml."""

    _instance: "HotlistConfig | None" = None

    def __new__(cls) -> "HotlistConfig":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._load()
        return cls._instance

    @classmethod
    def _reset_instance(cls) -> None:
        """Reset singleton instance (useful for testing)."""
        cls._instance = None

    def _get_file_path(self) -> Path:
        return config_directory() / "atbhotlist.xml"

    def _load(self) -> None:
        self._data = _deep_copy(DEFAULT_HOTLIST)
        path = self._get_file_path()

        if path.exists():
            try:
                tree = ET.parse(path)
                saved = xml_to_dict(tree.getroot(), self._data)
                if isinstance(saved, dict):
                    if "hotlist" in saved and isinstance(saved["hotlist"], dict):
                        saved = saved["hotlist"]
                    coerced = coerce_types(saved, self._data)
                    self._data.update(coerced)
            except Exception as e:
                logging.warning("Failed to load directory hotlist config from %s: %s", path, e)
        else:
            # Try to load default resource XML if available
            try:
                ref = importlib.resources.files("atbcmder.resources").joinpath("default_hotlist.xml")
                if hasattr(ref, "exists") and ref.exists():
                    with importlib.resources.as_file(ref) as res_path:
                        if res_path.exists():
                            tree = ET.parse(res_path)
                            saved = xml_to_dict(tree.getroot(), self._data)
                            if isinstance(saved, dict):
                                if "hotlist" in saved and isinstance(saved["hotlist"], dict):
                                    saved = saved["hotlist"]
                                coerced = coerce_types(saved, self._data)
                                self._data.update(coerced)
            except Exception as e:
                logging.debug("No default_hotlist.xml resource loaded: %s", e)

            # Migration: check legacy Config for bookmarks or hotlist
            migrated = False
            try:
                cfg = Config()
                old_bookmarks = cfg.get("bookmarks")
                if isinstance(old_bookmarks, list) and old_bookmarks:
                    items = self._data.get("items", [])
                    existing_paths = {i.get("path") for i in items if isinstance(i, dict)}
                    for p in old_bookmarks:
                        if isinstance(p, str) and p and p not in existing_paths:
                            items.append({"name": os.path.basename(p), "path": p})
                            existing_paths.add(p)
                    self._data["items"] = items
                    migrated = True

                old_hotlist = cfg.get("hotlist")
                if isinstance(old_hotlist, dict) and old_hotlist:
                    if "items" in old_hotlist and isinstance(old_hotlist["items"], list):
                        items = self._data.get("items", [])
                        existing_paths = {i.get("path") for i in items if isinstance(i, dict)}
                        for item in old_hotlist["items"]:
                            if isinstance(item, dict) and item.get("path") not in existing_paths:
                                items.append(item)
                                existing_paths.add(item.get("path"))
                        self._data["items"] = items
                    for k, v in old_hotlist.items():
                        if k != "items" and k in self._data:
                            self._data[k] = v
                    migrated = True
            except Exception as e:
                logging.warning("Failed during legacy hotlist migration: %s", e)

            if migrated or not path.exists():
                self.save()

    def load(self) -> None:
        self._load()

    def save(self) -> None:
        path = self._get_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        Config.write_xml(path, self._data, with_meta=False, app_version=get_current_version())

    def get(self, *args: Any, default: Any = None) -> Any:
        """
        Retrieve config value. Supports:
          get("hotlist", "items", default=[])
          get("items", default=[])
          get("hotlist", "add_target", False)
          get("add_target", False)
          get("hotlist") -> returns entire hotlist dict
          get() -> returns entire hotlist dict
        """
        if not args:
            return self._data

        keys = list(args)
        if keys[0] == "hotlist":
            keys.pop(0)
            if not keys:
                return self._data

        node: Any = self._data
        for i, k in enumerate(keys):
            if isinstance(node, dict) and k in node:
                node = node[k]
            else:
                if i == len(keys) - 1 and not isinstance(node, dict):
                    return node
                elif i == len(keys) - 2:
                    return default if default is not None else keys[-1]
                else:
                    return default
        return node

    def set(self, *keys_and_value: Any) -> None:
        """
        Set config value. Supports:
          set("hotlist", "items", value)
          set("items", value)
          set("hotlist", value_dict)
        """
        if not keys_and_value:
            return

        *keys, value = keys_and_value
        if not keys:
            return

        if keys[0] == "hotlist":
            keys = keys[1:]
            if not keys:
                if isinstance(value, dict):
                    self._data.update(value)
                return

        node = self._data
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value

    def update(self, overrides: dict[str, Any]) -> None:
        """Recursively update configuration with a dictionary of changes."""
        _deep_merge(self._data, overrides)


def find_missing_hotlist_items(items: list[Any]) -> list[dict[str, Any]]:
    """Return the hotlist entries whose local folder no longer exists.

    Network and archive URIs and paths with an unresolved variable (``%COMMANDER_PATH%``)
    are kept: their existence cannot be checked from here.
    """
    missing: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "").strip()
        if not path or "://" in path:
            continue
        expanded = os.path.expanduser(os.path.expandvars(path))
        if "%" in expanded or "$" in expanded:
            continue
        if not os.path.isdir(expanded):
            missing.append(item)
    return missing
