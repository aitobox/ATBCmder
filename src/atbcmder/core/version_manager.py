# src/atbcmder/core/version_manager.py
"""
Version management module.

Parses application version and release notes from the resources directory.
"""
import re
from pathlib import Path
from .i18n import current_language

def _get_note_path(lang: str = "en") -> Path:
    base_dir = Path(__file__).parent.parent / "resources" / "release"
    target_path = base_dir / f"ReleaseNote_{lang}.md"
    if target_path.exists():
        return target_path
    return base_dir / "ReleaseNote_en.md"

def _read_notes_text(lang: str = "en") -> str:
    try:
        return _get_note_path(lang).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""

def _parse_current_version(text: str) -> str:
    match = re.search(r"^CurrentVersion:\s*([^\s]+)", text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"

def _parse_release_notes(text: str, version: str) -> str:
    pattern = rf"(## {re.escape(version)}(?:\s+|$).*?(?=\n## |\Z))"
    match = re.search(pattern, text, re.DOTALL)
    return match.group(1).strip() if match else ""

def get_current_version() -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return "0.0.0"
    return _parse_current_version(text)

def get_release_notes(version: str) -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    return _parse_release_notes(text, version)

def get_all_release_notes() -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    # Strip the CurrentVersion line and the Release Note header
    text = re.sub(r"^CurrentVersion:\s*[^\s]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^Release Note:\n=+\n\n", "", text, flags=re.MULTILINE)
    return text.strip()
