"""
DSX plugin manager — discover and load search plugins.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
from pathlib import Path
from typing import Optional

from atbcmder.plugins.dsx.base_dsx import BaseDSXPlugin

logger = logging.getLogger(__name__)

# Ship these built-in plugins (stubs that work if deps are installed)
_BUILTIN_PLUGIN_DIRS = [
    "atbcmder.plugins.dsx",
]
_USER_PLUGIN_DIR = Path.home() / ".config" / "atbcmder" / "plugins" / "dsx"


class DSXPluginManager:
    """Manages discovery and loading of DSX search plugins."""

    def __init__(self) -> None:
        self._plugins: list[BaseDSXPlugin] = []

    # --- discovery ----------------------------------------------------------

    def discover(self) -> list[BaseDSXPlugin]:
        """Find and load all DSX plugins, built-in + user."""
        self._plugins.clear()

        # Load built-in plugins
        self._load_builtins()

        # Load user plugins from filesystem
        if _USER_PLUGIN_DIR.is_dir():
            for py_file in sorted(_USER_PLUGIN_DIR.glob("*.py")):
                if py_file.name.startswith("_"):
                    continue
                plugin = self._load_from_file(py_file)
                if plugin is not None:
                    self._plugins.append(plugin)

        return list(self._plugins)

    def _load_builtins(self) -> None:
        """Load built-in DSX plugins."""
        for plugin_cls in [
            _get_class("atbcmder.plugins.dsx.pdf_plugin", "PDFPlugin"),
            _get_class("atbcmder.plugins.dsx.office_plugin", "OfficePlugin"),
            _get_class("atbcmder.plugins.dsx.image_metadata", "ImageMetadataPlugin"),
            _get_class("atbcmder.plugins.dsx.source_ast", "SourceASTPlugin"),
        ]:
            if plugin_cls is not None:
                try:
                    self._plugins.append(plugin_cls())
                except Exception as exc:
                    logger.debug("Failed to initialize built-in DSX plugin %s: %s", plugin_cls, exc)

    def _load_from_file(self, filepath: Path) -> Optional[BaseDSXPlugin]:
        """Dynamically load a DSX plugin from a .py file."""
        try:
            spec = importlib.util.spec_from_file_location(filepath.stem, filepath)
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            # Look for a class that inherits BaseDSXPlugin
            for attr in dir(module):
                obj = getattr(module, attr)
                if (
                    isinstance(obj, type)
                    and issubclass(obj, BaseDSXPlugin)
                    and obj is not BaseDSXPlugin
                ):
                    return obj()
            return None
        except Exception:
            return None

    # --- query ---------------------------------------------------------------

    def list_plugins(self) -> list[BaseDSXPlugin]:
        """Return all loaded plugins."""
        return list(self._plugins)

    def get_plugin_for(self, filepath: str) -> Optional[BaseDSXPlugin]:
        """Find the first plugin that can handle *filepath*."""
        for plugin in self._plugins:
            if plugin.can_handle(filepath):
                return plugin
        return None

    def search_in_file(self, filepath: str, query: str, case_sensitive: bool = False) -> list[str]:
        """Search for *query* in *filepath* using any matching plugin."""
        plugin = self.get_plugin_for(filepath)
        if plugin is None:
            return []

        matches: list[str] = []
        query_cmp = query if case_sensitive else query.lower()
        for chunk in plugin.extract_content(filepath):
            chunk_cmp = chunk if case_sensitive else chunk.lower()
            if query_cmp in chunk_cmp:
                matches.append(chunk)
        return matches


def _get_class(module_path: str, class_name: str) -> Optional[type]:
    """Safely import a class, returning None on any error."""
    try:
        mod = importlib.import_module(module_path)
        return getattr(mod, class_name, None)
    except Exception:
        return None