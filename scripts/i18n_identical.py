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
IDENTICAL_OK: dict[str, frozenset[str]] = {}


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
