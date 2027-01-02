"""Names of Unicode blocks, for jumping around in a large font."""
from __future__ import annotations

from bisect import bisect_right
from typing import Sequence

#: First code point and name of each block; a block ends where the next one starts.
_BLOCKS: tuple[tuple[int, str], ...] = (
    (0x0000, "Basic Latin"), (0x0080, "Latin-1 Supplement"), (0x0100, "Latin Extended-A"),
    (0x0180, "Latin Extended-B"), (0x0250, "IPA Extensions"), (0x02B0, "Spacing Modifier Letters"),
    (0x0300, "Combining Diacritical Marks"), (0x0370, "Greek and Coptic"), (0x0400, "Cyrillic"),
    (0x0500, "Cyrillic Supplement"), (0x0530, "Armenian"), (0x0590, "Hebrew"), (0x0600, "Arabic"),
    (0x0700, "Syriac"), (0x0750, "Arabic Supplement"), (0x0780, "Thaana"), (0x07C0, "NKo"),
    (0x0800, "Samaritan"), (0x0840, "Mandaic"), (0x0860, "Syriac Supplement"), (0x0870, "Arabic Extended-B"),
    (0x08A0, "Arabic Extended-A"), (0x0900, "Devanagari"), (0x0980, "Bengali"), (0x0A00, "Gurmukhi"),
    (0x0A80, "Gujarati"), (0x0B00, "Oriya"), (0x0B80, "Tamil"), (0x0C00, "Telugu"), (0x0C80, "Kannada"),
    (0x0D00, "Malayalam"), (0x0D80, "Sinhala"), (0x0E00, "Thai"), (0x0E80, "Lao"), (0x0F00, "Tibetan"),
    (0x1000, "Myanmar"), (0x10A0, "Georgian"), (0x1100, "Hangul Jamo"), (0x1200, "Ethiopic"),
    (0x1380, "Ethiopic Supplement"), (0x13A0, "Cherokee"), (0x1400, "Unified Canadian Aboriginal Syllabics"),
    (0x1680, "Ogham"), (0x16A0, "Runic"), (0x1700, "Tagalog"), (0x1720, "Hanunoo"), (0x1740, "Buhid"),
    (0x1760, "Tagbanwa"), (0x1780, "Khmer"), (0x1800, "Mongolian"),
    (0x18B0, "Unified Canadian Aboriginal Syllabics Extended"), (0x1900, "Limbu"), (0x1950, "Tai Le"),
    (0x1980, "New Tai Lue"), (0x19E0, "Khmer Symbols"), (0x1A00, "Buginese"), (0x1A20, "Tai Tham"),
    (0x1AB0, "Combining Diacritical Marks Extended"), (0x1B00, "Balinese"), (0x1B80, "Sundanese"),
    (0x1BC0, "Batak"), (0x1C00, "Lepcha"), (0x1C50, "Ol Chiki"), (0x1C80, "Cyrillic Extended-C"),
    (0x1C90, "Georgian Extended"), (0x1CC0, "Sundanese Supplement"), (0x1CD0, "Vedic Extensions"),
    (0x1D00, "Phonetic Extensions"), (0x1D80, "Phonetic Extensions Supplement"),
    (0x1DC0, "Combining Diacritical Marks Supplement"), (0x1E00, "Latin Extended Additional"),
    (0x1F00, "Greek Extended"), (0x2000, "General Punctuation"), (0x2070, "Superscripts and Subscripts"),
    (0x20A0, "Currency Symbols"), (0x20D0, "Combining Diacritical Marks for Symbols"),
    (0x2100, "Letterlike Symbols"), (0x2150, "Number Forms"), (0x2190, "Arrows"),
    (0x2200, "Mathematical Operators"), (0x2300, "Miscellaneous Technical"), (0x2400, "Control Pictures"),
    (0x2440, "Optical Character Recognition"), (0x2460, "Enclosed Alphanumerics"), (0x2500, "Box Drawing"),
    (0x2580, "Block Elements"), (0x25A0, "Geometric Shapes"), (0x2600, "Miscellaneous Symbols"),
    (0x2700, "Dingbats"), (0x27C0, "Miscellaneous Mathematical Symbols-A"), (0x27F0, "Supplemental Arrows-A"),
    (0x2800, "Braille Patterns"), (0x2900, "Supplemental Arrows-B"),
    (0x2980, "Miscellaneous Mathematical Symbols-B"), (0x2A00, "Supplemental Mathematical Operators"),
    (0x2B00, "Miscellaneous Symbols and Arrows"), (0x2C00, "Glagolitic"), (0x2C60, "Latin Extended-C"),
    (0x2C80, "Coptic"), (0x2D00, "Georgian Supplement"), (0x2D30, "Tifinagh"), (0x2D80, "Ethiopic Extended"),
    (0x2DE0, "Cyrillic Extended-A"), (0x2E00, "Supplemental Punctuation"), (0x2E80, "CJK Radicals Supplement"),
    (0x2F00, "Kangxi Radicals"), (0x2FF0, "Ideographic Description Characters"),
    (0x3000, "CJK Symbols and Punctuation"), (0x3040, "Hiragana"), (0x30A0, "Katakana"), (0x3100, "Bopomofo"),
    (0x3130, "Hangul Compatibility Jamo"), (0x3190, "Kanbun"), (0x31A0, "Bopomofo Extended"),
    (0x31C0, "CJK Strokes"), (0x31F0, "Katakana Phonetic Extensions"), (0x3200, "Enclosed CJK Letters and Months"),
    (0x3300, "CJK Compatibility"), (0x3400, "CJK Unified Ideographs Extension A"),
    (0x4DC0, "Yijing Hexagram Symbols"), (0x4E00, "CJK Unified Ideographs"), (0xA000, "Yi Syllables"),
    (0xA490, "Yi Radicals"), (0xA4D0, "Lisu"), (0xA500, "Vai"), (0xA640, "Cyrillic Extended-B"),
    (0xA6A0, "Bamum"), (0xA700, "Modifier Tone Letters"), (0xA720, "Latin Extended-D"), (0xA800, "Syloti Nagri"),
    (0xA830, "Common Indic Number Forms"), (0xA840, "Phags-pa"), (0xA880, "Saurashtra"),
    (0xA8E0, "Devanagari Extended"), (0xA900, "Kayah Li"), (0xA930, "Rejang"),
    (0xA960, "Hangul Jamo Extended-A"), (0xA980, "Javanese"), (0xA9E0, "Myanmar Extended-B"), (0xAA00, "Cham"),
    (0xAA60, "Myanmar Extended-A"), (0xAA80, "Tai Viet"), (0xAAE0, "Meetei Mayek Extensions"),
    (0xAB00, "Ethiopic Extended-A"), (0xAB30, "Latin Extended-E"), (0xAB70, "Cherokee Supplement"),
    (0xABC0, "Meetei Mayek"), (0xAC00, "Hangul Syllables"), (0xD7B0, "Hangul Jamo Extended-B"),
    (0xD800, "Surrogates"), (0xE000, "Private Use Area"), (0xF900, "CJK Compatibility Ideographs"),
    (0xFB00, "Alphabetic Presentation Forms"), (0xFB50, "Arabic Presentation Forms-A"),
    (0xFE00, "Variation Selectors"), (0xFE10, "Vertical Forms"), (0xFE20, "Combining Half Marks"),
    (0xFE30, "CJK Compatibility Forms"), (0xFE50, "Small Form Variants"), (0xFE70, "Arabic Presentation Forms-B"),
    (0xFF00, "Halfwidth and Fullwidth Forms"), (0xFFF0, "Specials"),
    (0x10000, "Supplementary Multilingual Plane"), (0x1D400, "Mathematical Alphanumeric Symbols"),
    (0x1D800, "Supplementary Multilingual Plane"), (0x1F000, "Mahjong Tiles"), (0x1F030, "Domino Tiles"),
    (0x1F0A0, "Playing Cards"), (0x1F100, "Enclosed Alphanumeric Supplement"),
    (0x1F200, "Enclosed Ideographic Supplement"), (0x1F300, "Miscellaneous Symbols and Pictographs"),
    (0x1F600, "Emoticons"), (0x1F650, "Ornamental Dingbats"), (0x1F680, "Transport and Map Symbols"),
    (0x1F700, "Alchemical Symbols"), (0x1F780, "Geometric Shapes Extended"), (0x1F800, "Supplemental Arrows-C"),
    (0x1F900, "Supplemental Symbols and Pictographs"), (0x1FA00, "Chess Symbols"),
    (0x1FA70, "Symbols and Pictographs Extended-A"), (0x1FB00, "Symbols for Legacy Computing"),
    (0x1FC00, "Supplementary Multilingual Plane"), (0x20000, "CJK Unified Ideographs Extension B"),
    (0x2A700, "CJK Unified Ideographs Extensions C–F, I"), (0x2F800, "CJK Compatibility Ideographs Supplement"),
    (0x30000, "CJK Unified Ideographs Extensions G–H"), (0xE0000, "Tags"), (0xF0000, "Supplementary Private Use Area"),
)
_STARTS = [start for start, _name in _BLOCKS]


def block_name(codepoint: int) -> str:
    return _BLOCKS[max(0, bisect_right(_STARTS, codepoint) - 1)][1]


def blocks_of(codepoints: Sequence[int]) -> list[tuple[str, int, int]]:
    """Name, first index and size of each run of one block in the sorted *codepoints*."""
    runs: list[tuple[str, int, int]] = []
    index = 0
    while index < len(codepoints):
        block = max(0, bisect_right(_STARTS, codepoints[index]) - 1)
        end = len(codepoints)
        if block + 1 < len(_STARTS):
            end = bisect_right(codepoints, _STARTS[block + 1] - 1, index)
        end = max(end, index + 1)
        runs.append((_BLOCKS[block][1], index, end - index))
        index = end
    return runs
