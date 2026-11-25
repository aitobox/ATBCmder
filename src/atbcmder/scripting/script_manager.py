"""
Script manager — discover, list, and manage user Lua scripts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from atbcmder.core.config import config_directory

logger = logging.getLogger(__name__)

@dataclass
class ScriptInfo:
    """Metadata for a user script."""
    name: str
    filepath: str
    description: str = ""
    author: str = ""
    version: str = "1.0"
    enabled: bool = True


class ScriptManager:
    """Manage user Lua scripts."""

    def __init__(self) -> None:
        self._scripts: dict[str, ScriptInfo] = {}

    @property
    def scripts_dir(self) -> Path:
        """Return the scripts directory."""
        scripts_dir = config_directory() / "scripts"
        try:
            scripts_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.warning("Could not create scripts directory %s: %s", scripts_dir, exc)
        return scripts_dir

    def scan(self) -> list[ScriptInfo]:
        """Scan the scripts directory for ``.lua`` files."""
        self._scripts.clear()
        scripts_dir = self.scripts_dir

        if not scripts_dir.is_dir():
            return []

        for entry in sorted(scripts_dir.iterdir()):
            if entry.suffix == ".lua" and entry.is_file():
                info = self._parse_script(entry)
                self._scripts[info.name] = info

        return list(self._scripts.values())

    def _parse_script(self, filepath: Path) -> ScriptInfo:
        """Parse minimal metadata from a Lua script file."""
        name = filepath.stem
        description = ""
        author = ""

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("-- @description"):
                        description = line.split("=", 1)[-1].strip()
                    elif line.startswith("-- @author"):
                        author = line.split("=", 1)[-1].strip()
                    elif not line.startswith("--"):
                        break
        except (OSError, UnicodeDecodeError) as exc:
            logger.debug("Failed to parse script metadata from %s: %s", filepath, exc)

        return ScriptInfo(
            name=name,
            filepath=str(filepath),
            description=description,
            author=author,
        )

    def get_script(self, name: str) -> Optional[ScriptInfo]:
        """Find a script by name."""
        return self._scripts.get(name)

    def list_scripts(self) -> list[ScriptInfo]:
        """Return all discovered scripts."""
        return list(self._scripts.values())

    def delete_script(self, name: str) -> bool:
        """Delete a script file."""
        info = self.get_script(name)
        if info is None:
            return False
        try:
            Path(info.filepath).unlink()
            del self._scripts[name]
            return True
        except Exception:
            return False

    def create_script(self, name: str, content: str = "") -> bool:
        """Create a new script file."""
        if (
            not name
            or not name.strip()
            or "/" in name
            or "\\" in name
            or ".." in name
            or "\0" in name
            or name == "."
        ):
            return False
        scripts_root = self.scripts_dir.resolve()
        filepath = (scripts_root / f"{name}.lua").resolve()
        if filepath == scripts_root or not filepath.is_relative_to(scripts_root):
            return False
        if filepath.exists():
            return False
        default_content = content or f"-- {name}\n-- @description = \n-- @author = \n\nfunction Main()\n    DC.ShowMessage('Hello from {name}!')\nend\n\nMain()\n"
        try:
            filepath.write_text(default_content, encoding="utf-8")
            self._scripts[name] = self._parse_script(filepath)
            return True
        except Exception as exc:
            logger.warning("Failed to create script %s: %s", name, exc)
            return False