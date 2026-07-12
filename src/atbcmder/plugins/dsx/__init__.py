"""
DSX (Search) plugin system.

Plugins extend the search dialog with custom content parsers — e.g. PDF
text extraction, Office document text, image metadata, source code AST.

A DSX plugin implements :class:`BaseDSXPlugin` and is auto-discovered
from ``~/.config/doublecmd/plugins/dsx/`` or shipped built-in plugins.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterator, Optional

from atbcmder.plugins.dsx.base_dsx import BaseDSXPlugin
from atbcmder.plugins.dsx.plugin_manager import DSXPluginManager

__all__ = [
    "BaseDSXPlugin",
    "DSXPluginManager",
]