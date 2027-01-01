"""
Decide when a catalog entry may legitimately keep ``msgstr == msgid``.

Copying the English msgid into ``msgstr`` makes a catalog look complete while
the user still sees English. Some strings, however, read the same in every
language (``PDF``, ``1:1``, ``WebDAV``), and some words happen to be spelled the
same in one language (German ``Name``). :func:`is_identical_ok` accepts both:

* a msgid with no natural-language word left once placeholders, numbers,
  product names and technical tokens are removed, in every locale;
* a msgid listed in :data:`IDENTICAL_OK` for that locale.

Used by ``scripts.clear_identical`` and ``tests/i18n/test_catalog_honesty.py``.
"""
from __future__ import annotations

import re

# Names that stay in English in every locale. Multi-word names are removed
# before the msgid is split into words, so "Google Drive" does not leave "Drive".
PRODUCT_NAMES: tuple[str, ...] = (
    "Google Drive", "iCloud Drive", "Double Commander", "ATBCmder", "Dropbox",
    "Samba", "WebDAV", "OAuth", "macOS", "Windows", "Unix", "Linux", "Finder",
    "Lua", "Python", "Pro",
)

_PLACEHOLDER_RE = re.compile(
    r"%\([^)]*\)[-#0 +]*\d*(?:\.\d+)?[a-zA-Z]"  # %(name)s
    r"|%[-#0 +]*\d*(?:\.\d+)?[a-zA-Z%]"          # %s, %0.1f, %%
    r"|\{[^{}]*\}"                                # {host}
    r"|%\d+"                                      # %1 (Qt style)
)
_WORD_RE = re.compile(r"[A-Za-z]+")

# All-caps tokens that are still words a translator must see.
_CAPS_WORDS = frozenset({"UPPERCASE", "LOWERCASE", "FILTER", "ETA"})
# Lower-case unit symbols that read the same everywhere.
_UNIT_TOKENS = frozenset({"ms", "px", "dpi", "fps"})

# Per-locale msgids whose correct translation is the English text itself.
# Translation subtasks add an entry only after checking the word is really
# spelled that way in the language's UI vocabulary.
IDENTICAL_OK: dict[str, frozenset[str]] = {
    "ca": frozenset({
        "%.1f KB (%s bytes)",
        "%.2f GB (%s bytes)",
        "%.2f MB (%s bytes)",
        "%s bytes (%s)",
        "Angle:",
        "CRC / Mode",
        "Color:",
        "Documents",
        "Editor",
        "Error",
        "Error: %1",
        "Error: %s",
        "Ext",
        "General",
        "Mode",
        "Mode:",
        "Model:",
        "Mosaic",
        "No",
        "Normal",
        "Port:",
        "Protocol:",
        "Rectangle",
        "Terminal:",
        "Text",
        "Text (1)",
        "Total",
        "Total:",
        "bytes",
        "error",
        "Zoom",
    }),
    "cs": frozenset({
        "Cloud",
        "Editor",
        "Index",
        "Metadata",
        "Model:",
        "Port:",
        "Text",
        "Text (1)",
        "Video",
    }),
    "da": frozenset({
        "--- Separator ---",
        "<b>Destination:</b> %s<br>",
        "<b>Destination:</b> %s<br><br>",
        "Editor",
        "FILTER",
        "Filter",
        "Filter:",
        "Find",
        "Find (Ctrl+F)",
        "Find (⌘F)",
        "Find...",
        "Find:",
        "Hex (2)",
        "Info",
        "Menu",
        "Metadata",
        "Model:",
        "Navigation",
        "Normal",
        "Orange",
        "Pause",
        "Port:",
        "Printer",
        "Processor (CPU)",
        "Proportional",
        "Regex",
        "Separator",
        "Smart",
        "Start",
        "Status",
        "Stop",
        "System",
        "Terminal:",
        "Test",
        "Timeout:",
        "Timeouts",
        "Type",
        "Type:",
        "Version:",
        "Video",
        "Zoom",
    }),
    "de": frozenset({
        "Audio",
        "FILTER",
        "Filter",
        "Filter:",
        "Hex (2)",
        "Index",
        "Name",
        "Name:",
        "Navigation",
        "Normal",
        "Orange",
        "Packer",
        "Passphrase:",
        "Pause",
        "Plugins",
        "Proportional",
        "Regex",
        "Start",
        "Status",
        "System",
        "Tabs",
        "Terminal:",
        "Text",
        "Text (1)",
        "Version",
        "Version:",
        "Video",
    }),
    "es": frozenset({
        "%.1f KB (%s bytes)",
        "%.2f GB (%s bytes)",
        "%.2f MB (%s bytes)",
        "%s bytes (%s)",
        "Audio",
        "Color:",
        "Error",
        "Error: %1",
        "Error: %s",
        "Ext",
        "General",
        "No",
        "Normal",
        "Terminal:",
        "Total",
        "bytes",
        "error",
        "Zoom",
    }),
    "fr": frozenset({
        "Tables (%d)",
        "Volume (↑ / ↓)",
        "%1 applications",
        "%d pages",
        "Annotations (%d)",
        "Application",
        "Applications",
        "Applications (*.app)",
        "Archive (zip/7z/tar)",
        "Archive (zip/7z/rar/tar)",
        "Archives",
        "Archives (*.zip *.tar *.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.txz *.7z)",
        "Archives (*.zip *.tar *.tar.gz *.tgz *.tar.bz2 *.tbz2 *.tar.xz *.txz *.7z *.rar)",
        "Audio",
        "CRC / Mode",
        "Compression",
        "Configuration",
        "Configuration / options",
        "Danger",
        "Date",
        "Direction",
        "Documents",
        "Ext",
        "Extension",
        "Images",
        "Menu",
        "Mode",
        "Navigation",
        "Normal",
        "Options",
        "Orange",
        "Page %d / %d",
        "Pause",
        "Plugins",
        "Rectangle",
        "Source (⌘⇧V)",
        "Total",
        "Type",
        "Validation",
        "Version",
        "Destination",
    }),
    "hr": frozenset({
        "Audio",
        "Model:",
        "Terminal:",
        "Video",
    }),
    "hu": frozenset({
        "Index",
        "Maximum",
        "Port:",
    }),
    "it": frozenset({
        "Volume (↑ / ↓)",
        "Audio",
        "Backup",
        "Debug",
        "File: %s",
        "Letter",
        "No",
        "Password:",
        "Regex",
        "Timeout:",
        "Video",
        "password",
        "Zoom",
    }),
    "nb": frozenset({
        "FILTER",
        "Filter",
        "Filter:",
        "Info",
        "Metadata",
        "Normal",
        "Pause",
        "Port:",
        "Regex",
        "Smart",
        "Start",
        "Status",
        "System",
        "Terminal:",
        "Test",
        "Type",
        "Type:",
        "Video",
        "Zoom",
    }),
    "nl": frozenset({
        "Shuffle",
        "Volume (↑ / ↓)",
        " / %d items",
        "%.1f KB (%s bytes)",
        "%.2f GB (%s bytes)",
        "%.2f MB (%s bytes)",
        "%s bytes (%s)",
        "Audio",
        "Benchmark",
        "Conflict (%s)",
        "Details",
        "Ext",
        "FILTER",
        "Help",
        "Help — ATBCmder",
        "Info",
        "Interface:",
        "Letter",
        "Menu",
        "Model:",
        "Numlock",
        "Offset: %.1f MB / %.1f MB",
        "Offset: 0",
        "Parameters:",
        "Printer",
        "Processor (CPU)",
        "Protocol:",
        "Regex",
        "Reset",
        "Spreadsheets",
        "Status",
        "Stop",
        "Terminal:",
        "Tooltip",
        "Tooltip:",
        "Type:",
        "Video",
        "bytes",
        "Zoom",
    }),
    "nn": frozenset({
        "FILTER",
        "Filter",
        "Filter:",
        "Info",
        "Metadata",
        "Normal",
        "Pause",
        "Port:",
        "Regex",
        "Smart",
        "Start",
        "Status",
        "System",
        "Terminal:",
        "Test",
        "Type",
        "Type:",
        "Video",
        "Zoom",
    }),
    "pl": frozenset({
        "--- Separator ---",
        "Host:",
        "Menu",
        "Model:",
        "Port:",
        "Separator",
        "Terminal:",
    }),
    "pt": frozenset({
        "Volume (↑ / ↓)",
        "%.1f KB (%s bytes)",
        "%.2f GB (%s bytes)",
        "%.2f MB (%s bytes)",
        "%s bytes (%s)",
        "Editor",
        "Ext",
        "Hex (2)",
        "Interface:",
        "Menu",
        "Regex",
        "Terminal:",
        "Total",
        "Total:",
        "bytes",
        "Zoom",
    }),
    "pt_BR": frozenset({
        "Slide",
        "Volume (↑ / ↓)",
        "%.1f KB (%s bytes)",
        "%.2f GB (%s bytes)",
        "%.2f MB (%s bytes)",
        "%d slides",
        "%s bytes (%s)",
        "Editor",
        "Ext",
        "Hex (2)",
        "Interface:",
        "Menu",
        "Normal",
        "Regex",
        "Status",
        "Terminal:",
        "Total",
        "Total:",
        "bytes",
        "Zoom",
    }),
    "ro": frozenset({
        "--- Separator ---",
        "Audio",
        "Conflict (%s)",
        "Editor",
        "Ext",
        "Font:",
        "Index",
        "Model:",
        "Normal",
        "Port:",
        "Protocol:",
        "Regex",
        "Separator",
        "Terminal:",
        "Text",
        "Text (1)",
        "Total",
        "Total:",
        "Video",
        "[Semantic] %s $",
        "Zoom",
    }),
    "sk": frozenset({
        "Cloud",
        "Editor",
        "FILTER",
        "Filter",
        "Filter:",
        "Index",
        "Letter",
        "Model:",
        "Port:",
        "Text",
        "Text (1)",
        "Video",
    }),
    "sl": frozenset({
        "Filter",
        "Filter:",
        "Model:",
        "Terminal:",
        "Video",
    }),
    "sr": frozenset({
        "Audio",
        "FILTER",
        "Filter",
        "Filter:",
        "Info",
        "Model:",
        "Port:",
        "Status",
        "Terminal:",
        "Video",
    }),
    "sr@latin": frozenset({
        "Audio",
        "FILTER",
        "Filter",
        "Filter:",
        "Info",
        "Model:",
        "Port:",
        "Status",
        "Terminal:",
        "Video",
    }),
    "tr": frozenset({
        "Risk",
        "Terminal:",
    }),
}


def _is_word(token: str) -> bool:
    """Return True if *token* is a natural-language word a translator must see."""
    if token in _CAPS_WORDS:
        return True
    if len(token) < 2 or token.isupper() or token in _UNIT_TOKENS:
        return False  # "s", "ms", "KB", "GPU", "PDF"
    # CamelCase ids such as "SetExportCommand" (command ids used as descriptions).
    return not any(ch.isupper() for ch in token[1:])


def has_words(msgid: str) -> bool:
    """Return True if *msgid* contains at least one natural-language word."""
    text = _PLACEHOLDER_RE.sub(" ", msgid)
    for name in PRODUCT_NAMES:
        text = re.sub(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", " ", text)
    return any(_is_word(tok) for tok in _WORD_RE.findall(text))


def is_identical_ok(msgid: str, locale: str) -> bool:
    """Return True if ``msgstr == msgid`` is a valid translation for *locale*."""
    return not has_words(msgid) or msgid in IDENTICAL_OK.get(locale, frozenset())


def copies_msgid(msgid: str, msgstr: str, locale: str) -> bool:
    """Return True if *msgstr* only repeats the English *msgid*.

    Serbian catalogs also count English spelled out in Cyrillic ("Абоут" for
    "About"), which reads back as the msgid once transliterated.
    """
    if msgstr == msgid:
        return True
    if locale in ("sr", "sr@latin"):
        from scripts.sr_latin import to_latin

        return to_latin(msgstr) == msgid
    return False
