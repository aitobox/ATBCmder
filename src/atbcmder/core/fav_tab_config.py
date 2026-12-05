"""
Favorite Tabs configuration management singleton.
Stores and retrieves favorite tabs settings from atbfavtab.xml.
"""
import logging
from pathlib import Path
from typing import Any

import defusedxml.ElementTree as ET

from .config import Config, coerce_types, config_directory, xml_to_dict
from .version_manager import get_current_version


class FavTabConfig:
    """Singleton managing <config_dir>/atbfavtab.xml."""

    _instance: "FavTabConfig | None" = None

    def __new__(cls) -> "FavTabConfig":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._data = {}
            cls._instance._load()
        return cls._instance

    def _get_file_path(self) -> Path:
        return config_directory() / "atbfavtab.xml"

    def _load(self) -> None:
        self._data = {"last_loaded": "", "sets": []}
        path = self._get_file_path()
        if path.exists():
            try:
                tree = ET.parse(path)
                saved = xml_to_dict(tree.getroot(), self._data)
                if isinstance(saved, dict):
                    coerced = coerce_types(saved, self._data)
                    self._data.update(coerced)
            except Exception as e:
                logging.warning("Failed to load favorite tabs config from %s: %s", path, e)

        # JSON migration logic moved from config.py
        tabs_dir = config_directory() / "tabs"
        if tabs_dir.exists():
            existing_sets = {
                s.get("name") for s in self._data.get("sets", []) if isinstance(s, dict)
            }
            migrated = False
            migrated_files: list[Path] = []
            for json_file in sorted(tabs_dir.glob("*.json")):
                if json_file.stem not in existing_sets:
                    try:
                        import json

                        with open(json_file, "r", encoding="utf-8") as f:
                            data = json.load(f)
                        if "tabs" in data:
                            new_set = {
                                "name": json_file.stem,
                                "left_tabs": data["tabs"],
                                "right_tabs": [],
                            }
                            self._data["sets"].append(new_set)
                            migrated = True
                            migrated_files.append(json_file)
                    except Exception as e:
                        logging.warning("Failed to migrate tab file %s: %s", json_file, e)
                else:
                    migrated_files.append(json_file)
            if migrated:
                self.save()
            for jf in migrated_files:
                try:
                    jf.rename(jf.with_suffix(jf.suffix + ".migrated"))
                except OSError as exc:
                    logging.warning("Failed to mark migrated tab file %s: %s", jf, exc)

    def load(self) -> None:
        self._load()

    def save(self) -> None:
        path = self._get_file_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        Config.write_xml(path, self._data, with_meta=False, app_version=get_current_version())

    def get_sets(self) -> list[dict[str, Any]]:
        return self._data.get("sets", [])

    def set_sets(self, data: list[dict[str, Any]]) -> None:
        self._data["sets"] = data

    def get_last_loaded(self) -> str:
        return self._data.get("last_loaded", "")

    def set_last_loaded(self, name: str) -> None:
        self._data["last_loaded"] = name
