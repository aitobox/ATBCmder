"""
Editor package for ATBCmder.
"""
from .code_editor import CodeEditorWidget
from .replace_bar import EditorReplaceBar
from .status_bar import EditorStatusBar
from .window import EditorWindow

# Compatibility alias: EditorDialog is EditorWindow
EditorDialog = EditorWindow

__all__ = [
    "CodeEditorWidget",
    "EditorDialog",
    "EditorReplaceBar",
    "EditorStatusBar",
    "EditorWindow",
]
