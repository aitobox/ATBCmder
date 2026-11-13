"""
DSX plugin: Source code AST search (Python only currently).
"""

from __future__ import annotations

import ast as ast_module
from typing import Iterator


class SourceASTPlugin:
    """DSX plugin for searching Python source code AST."""

    EXTENSIONS = {".py"}

    def name(self) -> str:
        return "Source AST"

    def description(self) -> str:
        return "Search Python source code AST (functions, classes, strings)"

    def can_handle(self, filepath: str) -> bool:
        from pathlib import Path
        return Path(filepath).suffix.lower() in self.EXTENSIONS

    def extract_content(self, filepath: str) -> Iterator[str]:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                source = f.read()
            tree = ast_module.parse(source, filename=filepath)

            for node in ast_module.walk(tree):
                if isinstance(node, (ast_module.FunctionDef, ast_module.AsyncFunctionDef)):
                    yield f"function: {node.name} (line {node.lineno})"
                    # Extract docstring
                    doc = ast_module.get_docstring(node)
                    if doc:
                        yield doc
                elif isinstance(node, ast_module.ClassDef):
                    yield f"class: {node.name} (line {node.lineno})"
                    doc = ast_module.get_docstring(node)
                    if doc:
                        yield doc
        except SyntaxError as e:
            import logging
            logging.warning(f"SyntaxError in {filepath}: {e}")
            return
        except Exception as e:
            import logging
            logging.warning(f"Exception parsing {filepath}: {e}")
            return