# src/atbcmder/core/version_manager.py
"""
Version management module.

Parses application version and release notes from the resources directory.
"""
import re
from pathlib import Path
from .i18n import current_language

def _get_release_dir() -> Path:
    return Path(__file__).parent.parent / "resources" / "release"

def _get_note_path(lang: str = "en") -> Path:
    release_dir = _get_release_dir()
    if not release_dir.exists():
        return release_dir / "ReleaseNote_en.md"

    # Step 1: Exact match (e.g. 'zh_CN', 'zh_TW', 'en', 'ja')
    if lang:
        target = release_dir / f"ReleaseNote_{lang}.md"
        if target.is_file():
            return target

        # Step 2: Base language match (e.g. 'pt_BR' -> 'pt', 'sr@latin' -> 'sr', 'zh-CN' -> 'zh')
        base_lang = lang.split("_")[0].split("@")[0].split("-")[0]
        if base_lang and base_lang != lang:
            base_target = release_dir / f"ReleaseNote_{base_lang}.md"
            if base_target.is_file():
                return base_target

        # Step 3: Chinese family fallback (e.g. 'zh_HK', 'zh_MO' -> 'zh_CN')
        if base_lang == "zh":
            zh_cn_target = release_dir / "ReleaseNote_zh_CN.md"
            if zh_cn_target.is_file():
                return zh_cn_target

    # Step 4: Default English fallback
    en_target = release_dir / "ReleaseNote_en.md"
    if en_target.is_file():
        return en_target

    # Step 5: Defensive fallback: return first existing ReleaseNote_*.md or default path
    existing_notes = sorted(release_dir.glob("ReleaseNote_*.md"))
    if existing_notes:
        return existing_notes[0]

    return en_target

def list_supported_release_note_languages() -> list[str]:
    """Scan the release resource directory and return sorted list of supported language codes."""
    release_dir = _get_release_dir()
    if not release_dir.exists():
        return ["en"]
    langs = []
    for p in release_dir.glob("ReleaseNote_*.md"):
        m = re.match(r"^ReleaseNote_(.+)\.md$", p.name)
        if m:
            langs.append(m.group(1))
    return sorted(langs) if langs else ["en"]

def _read_notes_text(lang: str = "en") -> str:
    try:
        return _get_note_path(lang).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""

def _parse_current_version(text: str) -> str:
    match = re.search(r"^CurrentVersion:\s*([^\s]+)", text, re.MULTILINE)
    return match.group(1) if match else "0.0.0"

def _parse_semver(version: str | None) -> tuple[int, ...] | None:
    """
    Parse version string into a numeric tuple (major, minor, patch).
    Returns None if invalid.
    """
    if not version or not isinstance(version, str):
        return None
    v = version.strip()
    if v.startswith(("v", "V")):
        v = v[1:].strip()
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", v)
    if not m:
        return None
    parts = [int(p) if p is not None else 0 for p in m.groups()]
    return tuple(parts)

def _parse_release_sections(text: str) -> list[tuple[str, str]]:
    """
    Parse release note markdown into list of (version_string, section_text) tuples.
    """
    if not text:
        return []
    pattern = r"(^##\s+([^\s\(\)]+)[^\n]*\n[\s\S]*?)(?=(?:\n##\s+)|\Z)"
    matches = re.finditer(pattern, text, re.MULTILINE)
    sections: list[tuple[str, str]] = []
    for match in matches:
        section_text = match.group(1).strip()
        version_str = match.group(2).strip()
        sections.append((version_str, section_text))
    return sections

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

def get_incremental_release_notes(
    from_version: str | None = None,
    target_version: str | None = None,
) -> str:
    """
    Get incremental release notes between from_version and target_version.

    - If from_version is None: returns only the target_version section (fresh install).
    - If from_version is provided: parses semver and collects all sections where
      from_semver < section_semver <= target_semver.
    - If from_version is invalid: falls back to target_version section.
    - If target_version is None: defaults to get_current_version().
    """
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""

    if not target_version:
        target_version = _parse_current_version(text)

    # Case 1: Fresh install (from_version is None)
    if from_version is None:
        return _parse_release_notes(text, target_version)

    from_semver = _parse_semver(from_version)
    target_semver = _parse_semver(target_version)

    # Case 2: Invalid from_version or target_version -> fallback to target_version block
    if from_semver is None or target_semver is None:
        return _parse_release_notes(text, target_version)

    # Case 3: Same version or downgrade -> nothing to show
    if from_semver >= target_semver:
        return ""

    # Case 4: Incremental upgrade across versions
    sections = _parse_release_sections(text)
    matched_sections: list[str] = []
    for v_str, sec_text in sections:
        s_semver = _parse_semver(v_str)
        if s_semver is not None and from_semver < s_semver <= target_semver:
            matched_sections.append(sec_text)

    return "\n\n".join(matched_sections)

def get_all_release_notes() -> str:
    lang = current_language()
    text = _read_notes_text(lang)
    if not text:
        return ""
    # Strip the CurrentVersion line and the Release Note header
    text = re.sub(r"^CurrentVersion:\s*[^\s]+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^Release Note:\s*\n=+\s*\n*", "", text, flags=re.MULTILINE)
    return text.strip()

