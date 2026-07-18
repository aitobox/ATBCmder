# src/atbcmder/core/version_manager.py
"""
Version management module.

Parses application version and release notes from the resources directory.
"""
import re
from pathlib import Path

def _get_note_path() -> Path:
    return Path(__file__).parent.parent / "resources" / "ReleaseNote.md"

def _parse_current_version(text: str) -> str:
    match = re.search(r"^CurrentVersion:\s*([^\s]+)", text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"

def _parse_release_notes(text: str, version: str) -> str:
    pattern = rf"(## {re.escape(version)}.*?(?=\n## |\Z))"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""

def get_current_version() -> str:
    try:
        text = _get_note_path().read_text(encoding="utf-8")
        return _parse_current_version(text)
    except OSError:
        return "0.0.0"

def get_release_notes(version: str) -> str:
    try:
        text = _get_note_path().read_text(encoding="utf-8")
        return _parse_release_notes(text, version)
    except OSError:
        return ""
