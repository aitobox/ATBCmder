"""Double Commander-compatible quick search and filter matching."""
from __future__ import annotations

from dataclasses import dataclass
import fnmatch
from functools import lru_cache
import re
import unicodedata

from .config import Config


@dataclass(frozen=True, slots=True)
class QuickSearchOptions:
    match_beginning: bool = True
    match_ending: bool = True
    case_sensitive: bool = False
    items: str = "files_and_directories"
    diacritics: bool = True
    pinyin_search: bool = True

    @classmethod
    def from_config(cls, config: Config | None = None) -> QuickSearchOptions:
        cfg = config or Config()
        return cls(
            match_beginning=cfg.get("quick_search", "match_beginning", default=True),
            match_ending=cfg.get("quick_search", "match_ending", default=True),
            case_sensitive=cfg.get("quick_search", "case_sensitive", default=False),
            items=cfg.get("quick_search", "items", default="files_and_directories"),
            diacritics=cfg.get("quick_search", "diacritics", default=True),
            pinyin_search=bool(cfg.get("quick_search", "pinyin_search", default=True)),
        )


_LIGATURES = str.maketrans({
    "\u00c6": "AE", "\u00e6": "ae", "\u0152": "OE", "\u0153": "oe",
    "\u00df": "ss", "\u00d8": "O", "\u00f8": "o", "\u0141": "L", "\u0142": "l",
})


def _normalise(value: str, options: QuickSearchOptions) -> str:
    if not options.diacritics:
        value = value.translate(_LIGATURES)
        value = "".join(
            char for char in unicodedata.normalize("NFKD", value)
            if not unicodedata.combining(char)
        )
    return value if options.case_sensitive else value.casefold()


def _split_masks(text: str, *, filter_mode: bool) -> list[str]:
    separators = r"[;,]+" if filter_mode else r"[;,\s]+"
    masks = [part for part in re.split(separators, text) if part]
    return masks or [text]


def prepare_mask(mask: str, options: QuickSearchOptions) -> str:
    dot_index = mask.find(".")
    if dot_index > 0:
        last_dot = mask.rfind(".")
        stem, suffix = mask[:last_dot], mask[last_dot:]
        if not options.match_beginning:
            stem = "*" + stem
        if not options.match_ending:
            stem += "*"
        return stem + suffix + "*"

    if not options.match_beginning:
        mask = "*" + mask
    return mask + "*"


def prepare_filter_patterns(text: str, options: QuickSearchOptions, filter_mode: bool = False) -> list[str]:
    if not text:
        return []
    return [
        _normalise(prepare_mask(raw_mask, options), options)
        for raw_mask in _split_masks(text, filter_mode=filter_mode)
    ]


def pinyin_candidates(name: str) -> tuple[str, ...]:
    """Return pinyin match candidates for *name*, or ``()`` when it has no CJK text.

    Pure-ASCII names short-circuit before the cache so they never occupy a slot.
    """
    if not name or name.isascii():
        return ()
    return _pinyin_candidates_cached(name)


@lru_cache(maxsize=4096)
def _pinyin_candidates_cached(name: str) -> tuple[str, ...]:
    """Cached worker behind :func:`pinyin_candidates` (non-ASCII names only).

    The result holds the whole-name initials and full-syllable strings plus
    their suffixes starting at every Chinese character, so a prefix mask such
    as ``gz*`` matches ``2024工作总结`` or ``部门工资条`` at a syllable boundary.
    Non-CJK text (digits, punctuation, extensions) is carried through as-is.
    """
    try:
        from pypinyin import Style, lazy_pinyin
    except ImportError:
        return ()

    full = lazy_pinyin(name)
    initials = lazy_pinyin(name, style=Style.FIRST_LETTER)
    if len(full) != len(initials):
        return ("".join(initials), "".join(full))

    # Align tokens with the source text: a token equal to the source slice is
    # passthrough text; anything else stands for one Chinese character.
    cjk_starts: list[int] = []
    pos = 0
    for index, token in enumerate(full):
        if name.startswith(token, pos):
            pos += len(token)
        else:
            cjk_starts.append(index)
            pos += 1

    candidates: list[str] = ["".join(initials), "".join(full)]
    for index in cjk_starts:
        if index == 0:
            continue
        candidates.append("".join(initials[index:]))
        candidates.append("".join(full[index:]))
    return tuple(dict.fromkeys(candidates))


def matches_prepared_patterns(
    name: str,
    patterns: list[str],
    options: QuickSearchOptions,
    *,
    pinyin_initials: str = "",
    pinyin_full: str = "",
) -> bool:
    if not patterns:
        return True

    candidates = [name]
    if options.pinyin_search:
        extra = pinyin_candidates(name)
        if extra:
            candidates.extend(extra)
        else:
            # Fallback for callers supplying their own transliteration.
            candidates.extend(c for c in (pinyin_initials, pinyin_full) if c)

    normalised_candidates = [_normalise(candidate, options) for candidate in candidates]
    for pattern in patterns:
        if any(fnmatch.fnmatchcase(candidate, pattern) for candidate in normalised_candidates):
            return True
    return False


def matches_name(
    name: str,
    text: str,
    options: QuickSearchOptions,
    *,
    filter_mode: bool = False,
    pinyin_initials: str = "",
    pinyin_full: str = "",
) -> bool:
    if not text:
        return True
    patterns = prepare_filter_patterns(text, options, filter_mode=filter_mode)
    return matches_prepared_patterns(
        name,
        patterns,
        options,
        pinyin_initials=pinyin_initials,
        pinyin_full=pinyin_full,
    )


def item_type_matches(is_dir: bool, items: str) -> bool:
    if items == "files":
        return not is_dir
    if items == "directories":
        return is_dir
    return True


_MATCH_ALL_MASKS = frozenset({"*", "*.*"})


def parse_file_masks(text: str) -> list[str]:
    """Split a user mask list (``*.exe, *.xls;*.doc``) into casefolded globs.

    ``*`` and ``*.*`` mean "all files" (DOS/Total Commander convention), so a
    list made only of them, or of nothing, yields ``[]`` (no mask).
    """
    masks = [part.strip().casefold() for part in re.split(r"[;,]", text or "")]
    masks = [mask for mask in masks if mask]
    if all(mask in _MATCH_ALL_MASKS for mask in masks):
        return []
    return masks


def matches_file_masks(name: str, masks: list[str]) -> bool:
    """Case-insensitive exact glob match of *name* against parsed *masks*."""
    if not masks:
        return True
    folded = name.casefold()
    return any(mask in _MATCH_ALL_MASKS or fnmatch.fnmatchcase(folded, mask) for mask in masks)
