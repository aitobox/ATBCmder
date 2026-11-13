"""
macOS Finder color label tag reading.

Provides a read-only interface to macOS Finder color tags using the official
``NSWorkspace.tagsForItemAtURL`` API (macOS 10.9+). This approach is fully
compatible with the App Store sandbox — it works for any file the application
has read access to, without requiring raw xattr access or special entitlements.

Color tags are stored by macOS in the ``com.apple.metadata:_kMDItemUserTags``
extended attribute as a binary plist, but this module intentionally uses the
higher-level ``NSWorkspace`` API for stability and sandbox compliance.

On non-macOS platforms, or when PyObjC is unavailable, all functions return
empty results (``[]`` / ``None``) — no exceptions are raised to callers.

Read-only: tag writing is not implemented here. See issue #23 (backlog).
"""
from __future__ import annotations

import sys
from typing import Sequence

# ---------------------------------------------------------------------------
# Canonical Finder color tag definitions
# ---------------------------------------------------------------------------

#: Mapping of Finder tag name → canonical (R, G, B) display color.
#: Colors match the macOS Ventura / Sonoma Finder sidebar color swatches.
MACOS_FINDER_TAGS: dict[str, tuple[int, int, int]] = {
    "Red":    (255,  81,  81),
    "Orange": (255, 147,   0),
    "Yellow": (255, 214,  10),
    "Green":  ( 41, 201,  64),
    "Blue":   (  0, 122, 255),
    "Purple": (155,  89, 182),
    "Gray":   (142, 142, 147),
}

#: Finder's canonical display/sort order — matches the Finder sidebar
#: top-to-bottom order (Red first, Gray last).
MACOS_FINDER_TAG_ORDER: list[str] = [
    "Red", "Orange", "Yellow", "Green", "Blue", "Purple", "Gray"
]

#: Mapping of localized color tag names across supported macOS system languages
#: to canonical Finder tag names.
TAG_COLOR_CANONICAL: dict[str, str] = {
    # English (case-insensitive keys)
    "red": "Red", "orange": "Orange", "yellow": "Yellow",
    "green": "Green", "blue": "Blue", "purple": "Purple", "gray": "Gray", "grey": "Gray",
    # Simplified Chinese (macOS zh-Hans)
    "红色": "Red", "橙色": "Orange", "黄色": "Yellow",
    "绿色": "Green", "蓝色": "Blue", "紫色": "Purple", "灰色": "Gray",
    # Traditional Chinese (macOS zh-Hant)
    "紅色": "Red", "黃色": "Yellow", "綠色": "Green", "藍色": "Blue",
    # Japanese
    "レッド": "Red", "赤": "Red", "オレンジ": "Orange",
    "イエロー": "Yellow", "黄": "Yellow", "グリーン": "Green", "緑": "Green",
    "ブルー": "Blue", "青": "Blue", "パープル": "Purple", "紫": "Purple", "グレー": "Gray", "灰": "Gray",
    # French
    "rouge": "Red", "jaune": "Yellow",  # "orange" is shared with English
    "vert": "Green", "bleu": "Blue", "violet": "Purple", "gris": "Gray",
    # German
    "rot": "Red", "gelb": "Yellow", "grün": "Green", "blau": "Blue", "lila": "Purple", "grau": "Gray",
    # Spanish
    "rojo": "Red", "naranja": "Orange", "amarillo": "Yellow",
    "verde": "Green", "azul": "Blue", "morado": "Purple",  # "gris" is shared with French
    # Italian
    "rosso": "Red", "arancione": "Orange", "giallo": "Yellow",
    "blu": "Blue", "viola": "Purple", "grigio": "Gray",
    # Portuguese
    "vermelho": "Red", "laranja": "Orange", "amarelo": "Yellow",
    "roxo": "Purple", "cinza": "Gray",
    # Russian
    "красный": "Red", "оранжевый": "Orange", "желтый": "Yellow",
    "зеленый": "Green", "синий": "Blue", "фиолетовый": "Purple", "серый": "Gray",
    # Korean
    "빨간색": "Red", "주황색": "Orange", "노란색": "Yellow",
    "초록색": "Green", "파란색": "Blue", "보라색": "Purple", "회색": "Gray",

}

#: Finder classic label numbers (1..7) mapping to canonical color names
LABEL_NUMBER_TO_COLOR: dict[int, str] = {
    6: "Red",
    7: "Orange",
    5: "Yellow",
    2: "Green",
    4: "Blue",
    3: "Purple",
    1: "Gray",
}


def get_canonical_tag_name(tag_name: str) -> str | None:
    """Return the canonical English Finder tag name ('Red', 'Orange', etc.), or None if custom.

    Strips whitespace and legacy newline-delimited label indices (e.g. '红色\\n6' -> 'Red').
    """
    if not tag_name or not isinstance(tag_name, str):
        return None
    cleaned = tag_name.split("\n")[0].strip()
    if cleaned in MACOS_FINDER_TAGS:
        return cleaned
    canon = TAG_COLOR_CANONICAL.get(cleaned) or TAG_COLOR_CANONICAL.get(cleaned.lower())
    if canon and canon in MACOS_FINDER_TAGS:
        return canon
    return None


def resolve_tag_color(tag_name: str) -> tuple[int, int, int] | None:
    """Return the RGB tuple for a tag name, resolving canonical or localized names.

    Returns ``None`` if the tag is a custom tag with no standard color match.
    """
    canon = get_canonical_tag_name(tag_name)
    if canon is not None:
        return MACOS_FINDER_TAGS[canon]
    return None


def localize_tag_name(tag_name: str) -> str:
    """Return the localized display string for a Finder tag in the current UI language.

    Standard Finder colors are localized using explicit `tr(...)` calls.
    Custom user tags with no canonical color match are returned as-is (stripped of newline indices).
    """
    if not tag_name or not isinstance(tag_name, str):
        return ""
    canon = get_canonical_tag_name(tag_name)
    if canon is not None:
        from atbcmder.core.i18n import tr
        if canon == "Red":
            return tr("Red")
        elif canon == "Orange":
            return tr("Orange")
        elif canon == "Yellow":
            return tr("Yellow")
        elif canon == "Green":
            return tr("Green")
        elif canon == "Blue":
            return tr("Blue")
        elif canon == "Purple":
            return tr("Purple")
        elif canon == "Gray":
            return tr("Gray")
    return tag_name.split("\n")[0].strip()



# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _is_vfs_path(path: str) -> bool:
    """Return True if path is a virtual filesystem URI (vfs://, smb://, etc.)."""
    return path.startswith(("vfs://", "smb://", "sftp://", "ftp://", "nfs://"))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_color_tags(path: str) -> list[str]:
    """Return the list of Finder color tag names for the file at *path*.

    Uses ``NSURLTagNamesKey`` (App Store sandbox compatible).
    Falls back to ``NSURLLabelNumberKey`` for legacy Finder labels.

    Returns an empty list ``[]`` — never raises — for any of:
    - Non-macOS platform (``sys.platform != "darwin"``).
    - PyObjC / Foundation not installed (``ImportError``).
    - Virtual filesystem paths (``vfs://``, ``smb://``, etc.).
    - File not found, permission denied, or any other OS / runtime error.
    - Untagged files (NSURL returns ``None`` or ``[]``).

    Args:
        path: Absolute filesystem path to the file or directory.

    Returns:
        List of Finder tag name strings (e.g. ``["红色"]`` or ``["Red"]``).
        May include custom user-created tag names not in
        :data:`MACOS_FINDER_TAGS`.
    """
    if sys.platform != "darwin":
        return []

    if _is_vfs_path(path):
        return []

    try:
        import objc
        from Foundation import NSURL, NSURLTagNamesKey, NSURLLabelNumberKey  # type: ignore[import]

        with objc.autorelease_pool():
            url = NSURL.fileURLWithPath_(path)
            success, tags, _error = url.getResourceValue_forKey_error_(None, NSURLTagNamesKey, None)
            if success and tags:
                return list(tags)

            # Fallback for files tagged with legacy Finder labels only
            s_num, label_num, _ = url.getResourceValue_forKey_error_(None, NSURLLabelNumberKey, None)
            if s_num and label_num in LABEL_NUMBER_TO_COLOR:
                return [LABEL_NUMBER_TO_COLOR[label_num]]

            return []
    except Exception:  # noqa: BLE001 — never propagate to caller
        return []


def get_primary_tag(path: str) -> str | None:
    """Return the first Finder color tag name for *path*, or ``None`` if untagged.

    Convenience wrapper around :func:`get_color_tags` for callers that only
    need the primary (first) tag — e.g. for column display or sort keys.

    Args:
        path: Absolute filesystem path to the file or directory.

    Returns:
        First tag name string (e.g. ``"Red"``), or ``None`` if no tags.
    """
    tags = get_color_tags(path)
    return tags[0] if tags else None
