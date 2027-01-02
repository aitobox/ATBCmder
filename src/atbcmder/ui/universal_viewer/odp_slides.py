"""Slides of OpenDocument presentations (.odp) as HTML, close to their layout. Qt-free."""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from typing import BinaryIO, Callable, Iterator, Union
from xml.etree.ElementTree import Element

from .odf_render import OdfRenderer
from .odf_styles import DRAW, OFFICE, PRESENTATION, SVG, TEXT, OdfError, OdfStyles, pixels, read_xml

#: Parts of the slide master that only repeat on every slide.
_REPEATED = frozenset({"footer", "header", "date-time", "page-number"})
_MAX_GROUPS = 20


@dataclass
class OdpSlide:
    """One slide: its title as text, the rest as HTML, and the speaker notes."""

    title: str = ""
    body: str = ""
    notes: str = ""


@dataclass
class _Shape:
    node: Element
    kind: str
    x: float
    y: float
    width: float
    height: float
    html: str = ""


def _shapes(parent: Element, depth: int = 0) -> Iterator[_Shape]:
    for node in parent:
        if node.tag == DRAW + "g" and depth < _MAX_GROUPS:
            yield from _shapes(node, depth + 1)
        elif isinstance(node.tag, str) and node.tag.startswith(DRAW):
            if node.get(PRESENTATION + "placeholder") != "true":
                x, y, width, height = (pixels(node.get(SVG + name)) for name in ("x", "y", "width", "height"))
                yield _Shape(node, node.get(PRESENTATION + "class", ""), x, y, width, height)


def _plain(node: Element) -> str:
    lines = (" ".join("".join(item.itertext()).split()) for item in node.iter()
             if item.tag in (TEXT + "p", TEXT + "h"))
    return "\n".join(line for line in lines if line)


def _lines_of(shapes: list[_Shape]) -> list[list[_Shape]]:
    """Group shapes that stand side by side; lines go from top to bottom, shapes from left to right."""
    lines: list[list[_Shape]] = []
    for shape in sorted(shapes, key=lambda item: item.y):
        line = lines[-1] if lines else []
        beside = bool(line) and shape.height > 0 and all(
            min(other.y + other.height, shape.y + shape.height) - max(other.y, shape.y)
            > 0.5 * min(other.height, shape.height)
            and (other.x + other.width <= shape.x + 10 or shape.x + shape.width <= other.x + 10)
            for other in line)
        if beside:
            line.append(shape)
        else:
            lines.append([shape])
    for line in lines:
        line.sort(key=lambda item: item.x)
    return lines


def _render_slide(page: Element, renderer: OdfRenderer, number: int) -> OdpSlide:
    slide = OdpSlide()
    shown: list[_Shape] = []
    for shape in _shapes(page):
        if shape.kind in _REPEATED:
            continue
        if shape.kind == "title" and not slide.title:
            slide.title = _plain(shape.node).replace("\n", " ")
            continue
        is_frame = shape.node.tag == DRAW + "frame"
        shape.html = renderer.html_of([shape.node] if is_frame else shape.node, font_sizes=False)
        if shape.html:
            shown.append(shape)
    if not slide.title and shown and (text := _plain(shown[0].node)) and "\n" not in text and len(text) < 120:
        slide.title = text
        del shown[0]
    slide.title = slide.title or page.get(DRAW + "name") or f"{number}"
    parts = []
    for line in _lines_of(shown):
        if len(line) == 1:
            parts.append(line[0].html)
            continue
        total = sum(shape.width for shape in line) or 1
        cells = "".join(f'<td width="{max(5, round(100 * shape.width / total))}%">{shape.html}</td>' for shape in line)
        parts.append(f'<table width="100%" cellpadding="8"><tr>{cells}</tr></table>')
    slide.body = "".join(parts)
    notes = page.find(PRESENTATION + "notes")
    slide.notes = _plain(notes) if notes is not None else ""
    return slide


def render_slides(
    source: Union[str, BinaryIO], *, max_image_width: int = 720, check: Callable[[], None] = lambda: None,
) -> list[OdpSlide]:
    """All slides of an ``.odp`` file."""
    with zipfile.ZipFile(source) as archive:
        content = read_xml(archive, "content.xml")
        body = None if content is None else content.find(f"{OFFICE}body/{OFFICE}presentation")
        if body is None:
            raise OdfError("content.xml")
        renderer = OdfRenderer(
            archive, OdfStyles(read_xml(archive, "styles.xml"), content), max_image_width=max_image_width, check=check)
        return [_render_slide(page, renderer, number)
                for number, page in enumerate(body.iter(DRAW + "page"), start=1)]
