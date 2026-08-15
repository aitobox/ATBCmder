"""
Text editor dialog (F4) for creating and editing files (Backward compatibility alias).
"""
from __future__ import annotations

from .window import EditorWindow

# Compatibility alias: EditorDialog is EditorWindow
EditorDialog = EditorWindow

__all__ = ["EditorDialog", "EditorWindow"]
