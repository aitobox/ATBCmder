"""Styles of OpenDocument files, translated to CSS that Qt rich text understands. Qt-free."""
from __future__ import annotations

import colorsys
import re
import zipfile
from dataclasses import dataclass, field
from typing import Iterator, Optional
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as defused_ET

OFFICE = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
STYLE = "{urn:oasis:names:tc:opendocument:xmlns:style:1.0}"
TEXT = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
TABLE = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
DRAW = "{urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
FO = "{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}"
SVG = "{urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0}"
PRESENTATION = "{urn:oasis:names:tc:opendocument:xmlns:presentation:1.0}"
XLINK = "{http://www.w3.org/1999/xlink}"

MAX_XML_BYTES = 100 * 1024 * 1024
_MAX_PARENTS = 20
#: Opacity of background colours, up to 255.
_TINT = 70
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_LENGTH = re.compile(r"(-?\d+(?:\.\d+)?)(cm|mm|in|pt|pc|px)")
_PIXELS = {"cm": 96 / 2.54, "mm": 96 / 25.4, "in": 96.0, "pt": 96 / 72, "pc": 16.0, "px": 1.0}
_ALIGN = {"start": "left", "left": "left", "end": "right", "right": "right", "center": "center", "justify": "justify"}


class OdfError(ValueError):
    """The file is not a readable OpenDocument file."""


def read_member(archive: zipfile.ZipFile, name: str, limit: int) -> Optional[bytes]:
    """Content of *name*, or ``None`` when it is missing, encrypted, damaged, or larger than *limit*."""
    try:
        info = archive.getinfo(name)
        if info.file_size > limit or info.flag_bits & 1:
            return None
        with archive.open(info) as stream:
            data = stream.read(limit + 1)
    except (KeyError, OSError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile):  # optional part; the document shows without it
        return None
    return data if len(data) <= limit else None


def read_xml(archive: zipfile.ZipFile, name: str) -> Optional[Element]:
    data = read_member(archive, name, MAX_XML_BYTES)
    return None if data is None else defused_ET.fromstring(data)


def pixels(length: Optional[str]) -> float:
    """A length such as ``2.5cm`` in pixels; 0 when it is missing or relative."""
    found = _LENGTH.fullmatch(length or "")
    return float(found[1]) * _PIXELS[found[2]] if found else 0.0


def _rgb(color: str) -> tuple[float, float, float]:
    return int(color[1:3], 16) / 255, int(color[3:5], 16) / 255, int(color[5:7], 16) / 255


def text_color(color: Optional[str]) -> str:
    """A colour that can be read on light and dark pages alike; greys are left to the theme."""
    if not color or not _COLOR.fullmatch(color):
        return ""
    hue, light, saturation = colorsys.rgb_to_hls(*_rgb(color))
    if saturation < 0.25 or not 0.05 < light < 0.95:
        return ""
    for _step in range(20):
        red, green, blue = colorsys.hls_to_rgb(hue, light, saturation)
        luminance = 0.2126 * red ** 2.2 + 0.7152 * green ** 2.2 + 0.0722 * blue ** 2.2
        if luminance < 0.14:
            light = min(0.9, light + 0.04)
        elif luminance > 0.4:
            light = max(0.1, light - 0.04)
        else:
            break
    return f"rgb({round(red * 255)},{round(green * 255)},{round(blue * 255)})"


def has_tint(color: Optional[str]) -> bool:
    return bool(color and _COLOR.fullmatch(color)) and color.lower() != "#" + "f" * 6


def background(color: Optional[str]) -> str:
    """A tint of *color* that leaves the text of either theme readable."""
    if not color or not has_tint(color):
        return ""
    red, green, blue = _rgb(color)
    return f"rgba({round(red * 255)},{round(green * 255)},{round(blue * 255)},{_TINT})"


@dataclass
class _Style:
    parent: str = ""
    list_style: str = ""
    css: dict[str, str] = field(default_factory=dict)
    cell_color: str = ""
    breaks_before: bool = False
    breaks_after: bool = False


class OdfStyles:
    """Named and automatic styles of one document."""

    def __init__(self, *roots: Optional[Element]) -> None:
        self._styles: dict[tuple[str, str], _Style] = {}
        self._css: dict[tuple[str, str], str] = {}
        #: For each list style, whether its levels are numbered.
        self._numbered: dict[str, dict[int, bool]] = {}
        for root in roots:
            for group in () if root is None else root:
                if group.tag in (OFFICE + "styles", OFFICE + "automatic-styles", OFFICE + "master-styles"):
                    self._read(group)

    def _read(self, group: Element) -> None:
        for node in group:
            if node.tag == STYLE + "style":
                key = (node.get(STYLE + "family", ""), node.get(STYLE + "name", ""))
                self._styles[key] = self._parse(node)
            elif node.tag == TEXT + "list-style":
                self._numbered[node.get(STYLE + "name", "")] = {
                    int(level.get(TEXT + "level", "1")): level.tag == TEXT + "list-level-style-number"
                    and bool(level.get(STYLE + "num-format"))
                    for level in node if level.get(TEXT + "level", "1").isdecimal()
                }

    @staticmethod
    def _parse(node: Element) -> _Style:
        style = _Style(node.get(STYLE + "parent-style-name", ""), node.get(STYLE + "list-style-name", ""))
        css = style.css
        for properties in node:
            get = properties.get
            if properties.tag == STYLE + "text-properties":
                if weight := get(FO + "font-weight"):
                    heavy = weight == "bold" or (weight.isdecimal() and int(weight) >= 600)
                    css["font-weight"] = "bold" if heavy else "normal"
                if slant := get(FO + "font-style"):
                    css["font-style"] = "italic" if slant in ("italic", "oblique") else "normal"
                lines = [name for name, attribute in (
                    ("underline", "text-underline-style"), ("line-through", "text-line-through-style"),
                ) if get(STYLE + attribute, "none") != "none"]
                if lines:
                    css["text-decoration"] = " ".join(lines)
                if color := text_color(get(FO + "color")):
                    css["color"] = color
                if tint := background(get(FO + "background-color")):
                    css["background-color"] = tint
                position = get(STYLE + "text-position", "").split(" ")[0]
                if position and position not in ("0%", "0"):
                    low = position == "sub" or position.startswith("-")
                    css["vertical-align"] = "sub" if low else "super"
                if size := re.fullmatch(r"(\d+(?:\.\d+)?)pt", get(FO + "font-size", "")):
                    css["font-size"] = f"{min(48.0, max(6.0, float(size[1]))):g}pt"
            elif properties.tag == STYLE + "paragraph-properties":
                if align := _ALIGN.get(get(FO + "text-align", "")):
                    css["text-align"] = align
                if margin := pixels(get(FO + "margin-left")):
                    css["margin-left"] = f"{min(400, max(0, round(margin)))}px"
                if indent := pixels(get(FO + "text-indent")):
                    css["text-indent"] = f"{min(200, max(-200, round(indent)))}px"
                if tint := background(get(FO + "background-color")):
                    css["background-color"] = tint
                style.breaks_before = get(FO + "break-before") == "page"
                style.breaks_after = get(FO + "break-after") == "page"
            elif properties.tag == STYLE + "table-cell-properties":
                color = get(FO + "background-color", "")
                style.cell_color = f"#{_TINT:02x}{color[1:]}" if has_tint(color) else ""
        return style

    def _chain(self, family: str, name: str) -> Iterator[_Style]:
        """The style and its parents, nearest first."""
        for _depth in range(_MAX_PARENTS):
            style = self._styles.get((family, name))
            if style is None:
                return
            yield style
            name = style.parent

    def css(self, family: str, name: Optional[str], *skip: str) -> str:
        """Declarations of a style including what it inherits, except for the properties in *skip*."""
        if not name:
            return ""
        key = (family + "|".join(skip), name)
        if key not in self._css:
            merged: dict[str, str] = {}
            for style in self._chain(family, name):
                for prop, value in style.css.items():
                    merged.setdefault(prop, value)
            self._css[key] = ";".join(f"{prop}:{value}" for prop, value in merged.items() if prop not in skip)
        return self._css[key]

    def cell_color(self, name: Optional[str]) -> str:
        """Background of a table cell in Qt's notation with opacity."""
        return next((style.cell_color for style in self._chain("table-cell", name or "") if style.cell_color), "")

    def breaks(self, name: Optional[str]) -> tuple[bool, bool]:
        """Whether a paragraph starts a page, and whether the next one does."""
        style = self._styles.get(("paragraph", name or ""))
        return (style.breaks_before, style.breaks_after) if style else (False, False)

    def is_numbered(self, list_style: str, level: int) -> bool:
        return self._numbered.get(list_style, {}).get(level, False)

    def list_style_of(self, name: Optional[str]) -> str:
        return next((style.list_style for style in self._chain("paragraph", name or "") if style.list_style), "")
