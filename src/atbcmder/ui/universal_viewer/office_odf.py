"""Zero-dependency OpenDocument (.ods, .odp) parsers and PPTX Charts/SmartArt extractors.

All XML parsing uses Python's standard ``zipfile`` and ``xml.etree.ElementTree``
so spreadsheets (.ods) and presentations (.odp) preview cleanly with zero extra
third-party dependencies.
"""
from __future__ import annotations

import base64
import logging
import mimetypes
import posixpath
import defusedxml.ElementTree as defused_ET
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from typing import Any, Optional

_log = logging.getLogger(__name__)

# OpenDocument XML namespaces
_NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
_NS_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_NS_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_NS_DRAW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
_NS_PRESENTATION = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
_NS_XLINK = "http://www.w3.org/1999/xlink"

# Hard safety caps for repeated cells/rows in ODS files
MAX_ODS_ROWS: int = 50_000
MAX_ODS_COLS: int = 1_000
MAX_ODP_IMAGE_BYTES: int = 20 * 1024 * 1024


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


# ---------------------------------------------------------------------------
# ODS (OpenDocument Spreadsheet)
# ---------------------------------------------------------------------------

@dataclass
class OdsSheetData:
    """Parsed rows and optional formula map for one ODS worksheet."""

    name: str
    rows: list[list[str]] = field(default_factory=list)
    formulas: dict[tuple[int, int], str] = field(default_factory=dict)


def _ods_cell_text(cell_el: ET.Element) -> str:
    """Extract display text from an ODS ``<table:table-cell>`` element."""
    paragraphs: list[str] = []
    for p in cell_el.findall(f"{{{_NS_TEXT}}}p"):
        text = "".join(p.itertext())
        paragraphs.append(text)
    if paragraphs:
        return "\n".join(paragraphs)
    for attr in (
        f"{{{_NS_OFFICE}}}value",
        f"{{{_NS_OFFICE}}}date-value",
        f"{{{_NS_OFFICE}}}time-value",
        f"{{{_NS_OFFICE}}}boolean-value",
        f"{{{_NS_OFFICE}}}string-value",
    ):
        val = cell_el.get(attr)
        if val is not None:
            return val
    return ""


def _normalize_ods_formula(raw: str) -> str:
    """Strip OpenFormula prefix (e.g. ``of:=SUM([.A1:.A3])`` -> ``=SUM([.A1:.A3])``)."""
    s = raw.strip()
    if s.startswith("of:="):
        return s[3:]
    if s.startswith("oooc:="):
        return s[5:]
    return s


def parse_ods_workbook(filepath: str) -> list[OdsSheetData]:
    """Parse an OpenDocument Spreadsheet (``.ods``) into sheets of string rows.

    Properly expands ``table:number-columns-repeated`` and
    ``table:number-rows-repeated`` while trimming trailing empty padding cells
    and rows so sparse LibreOffice sheets do not blow up memory.
    """
    with zipfile.ZipFile(filepath, "r") as zf:
        content_xml = zf.read("content.xml")

    root = defused_ET.fromstring(content_xml)
    sheets: list[OdsSheetData] = []

    for tbl in root.iter(f"{{{_NS_TABLE}}}table"):
        name = tbl.get(f"{{{_NS_TABLE}}}name") or f"Sheet {len(sheets) + 1}"
        rows: list[list[str]] = []
        formulas: dict[tuple[int, int], str] = {}

        for row_el in tbl.findall(f"{{{_NS_TABLE}}}table-row"):
            try:
                row_repeat = int(row_el.get(f"{{{_NS_TABLE}}}number-rows-repeated", "1"))
            except ValueError:
                row_repeat = 1
            row_repeat = max(1, min(row_repeat, MAX_ODS_ROWS - len(rows)))

            row_vals: list[str] = []
            row_formulas: dict[int, str] = {}

            for child in row_el:
                lname = _local(child.tag)
                if lname not in ("table-cell", "covered-table-cell"):
                    continue
                try:
                    col_repeat = int(child.get(f"{{{_NS_TABLE}}}number-columns-repeated", "1"))
                except ValueError:
                    col_repeat = 1

                val = "" if lname == "covered-table-cell" else _ods_cell_text(child)
                formula_raw = child.get(f"{{{_NS_TABLE}}}formula")
                formula = _normalize_ods_formula(formula_raw) if formula_raw else ""

                # Cap huge repeated empty cell runs to avoid 16,384 trailing blanks
                remaining_cols = MAX_ODS_COLS - len(row_vals)
                if remaining_cols <= 0:
                    break
                if not val and not formula and col_repeat > 64:
                    # Only keep empty filler if a non-empty cell comes later; handled by trimming below
                    effective_repeat = min(col_repeat, remaining_cols)
                else:
                    effective_repeat = min(col_repeat, remaining_cols)

                start_col = len(row_vals)
                row_vals.extend([val] * effective_repeat)
                if formula:
                    for offset in range(effective_repeat):
                        row_formulas[start_col + offset] = formula

            # Trim trailing empty cells on each row
            while row_vals and row_vals[-1] == "":
                row_vals.pop()

            if not row_vals:
                # Skip huge trailing empty repeated row blocks (e.g., 1,048,576 empty rows)
                if row_repeat > 32:
                    continue
                for _ in range(row_repeat):
                    if len(rows) >= MAX_ODS_ROWS:
                        break
                    rows.append([])
                continue

            for _ in range(row_repeat):
                if len(rows) >= MAX_ODS_ROWS:
                    break
                r_idx = len(rows)
                rows.append(list(row_vals))
                for c_idx, f_str in row_formulas.items():
                    if c_idx < len(row_vals):
                        formulas[(r_idx, c_idx)] = f_str

        # Trim trailing completely empty rows
        while rows and not any(rows[-1]):
            rows.pop()

        sheets.append(OdsSheetData(name=name, rows=rows, formulas=formulas))

    return sheets


# ---------------------------------------------------------------------------
# ODP (OpenDocument Presentation)
# ---------------------------------------------------------------------------

@dataclass
class OdpSlide:
    """Extracted content for one slide in an ``.odp`` deck."""

    title: str
    body_paragraphs: list[str] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    images: list[tuple[str, str]] = field(default_factory=list)  # (mime_type, base64_data)
    notes: str = ""


def parse_odp_slides(filepath: str) -> list[OdpSlide]:
    """Parse an OpenDocument Presentation (``.odp``) into structured slides."""
    slides: list[OdpSlide] = []
    with zipfile.ZipFile(filepath, "r") as zf:
        content_xml = zf.read("content.xml")
        names_set = set(zf.namelist())

        root = defused_ET.fromstring(content_xml)
        for idx, page in enumerate(root.iter(f"{{{_NS_DRAW}}}page"), start=1):
            title = ""
            body_paragraphs: list[str] = []
            tables: list[list[list[str]]] = []
            images: list[tuple[str, str]] = []
            notes_parts: list[str] = []

            for child in page:
                lname = _local(child.tag)
                if lname == "notes":
                    for p in child.iter(f"{{{_NS_TEXT}}}p"):
                        t = "".join(p.itertext()).strip()
                        if t:
                            notes_parts.append(t)
                    continue

                if lname == "frame":
                    pres_class = (child.get(f"{{{_NS_PRESENTATION}}}class") or "").lower()

                    # Embedded table inside frame
                    for tbl in child.findall(f"{{{_NS_TABLE}}}table"):
                        tbl_rows: list[list[str]] = []
                        for tr_el in tbl.findall(f"{{{_NS_TABLE}}}table-row"):
                            r_vals: list[str] = []
                            for tc_el in tr_el.findall(f"{{{_NS_TABLE}}}table-cell"):
                                r_vals.append(_ods_cell_text(tc_el).strip())
                            if r_vals:
                                tbl_rows.append(r_vals)
                        if tbl_rows:
                            tables.append(tbl_rows)

                    # Embedded image inside frame
                    for img_el in child.findall(f"{{{_NS_DRAW}}}image"):
                        href = img_el.get(f"{{{_NS_XLINK}}}href") or ""
                        norm_href = posixpath.normpath(href).lstrip("./")
                        if norm_href in names_set:
                            try:
                                blob = zf.read(norm_href)
                                if blob and len(blob) <= MAX_ODP_IMAGE_BYTES:
                                    mime = mimetypes.guess_type(norm_href)[0] or "image/png"
                                    b64 = base64.b64encode(blob).decode("ascii")
                                    images.append((mime, b64))
                            except Exception as exc:  # unreadable or corrupt embedded ODP image; skip it
                                _log.debug("Skipping ODP image %s: %s", norm_href, exc)

                    # Text boxes
                    for tb in child.findall(f"{{{_NS_DRAW}}}text-box"):
                        frame_lines: list[str] = []
                        for p in tb.iter(f"{{{_NS_TEXT}}}p"):
                            t = "".join(p.itertext()).strip()
                            if t:
                                frame_lines.append(t)
                        if not frame_lines:
                            continue
                        if pres_class == "title" and not title:
                            title = " ".join(frame_lines)
                        else:
                            if not title and pres_class in ("", "subtitle") and not body_paragraphs:
                                title = frame_lines[0]
                                body_paragraphs.extend(frame_lines[1:])
                            else:
                                body_paragraphs.extend(frame_lines)

            if not title:
                title = page.get(f"{{{_NS_DRAW}}}name") or f"Slide {idx}"

            slides.append(
                OdpSlide(
                    title=title,
                    body_paragraphs=body_paragraphs,
                    tables=tables,
                    images=images,
                    notes="\n".join(notes_parts),
                )
            )
    return slides


# ---------------------------------------------------------------------------
# PPTX Charts & SmartArt text extraction
# ---------------------------------------------------------------------------

@dataclass
class PptxChartData:
    """Extracted chart title, categories, and series data from a PPTX chart XML."""

    title: str = ""
    categories: list[str] = field(default_factory=list)
    series: list[tuple[str, list[str]]] = field(default_factory=list)


def parse_chart_xml(xml_bytes: bytes) -> Optional[PptxChartData]:
    """Parse DrawingML ``ppt/charts/chart*.xml`` into labels and series values."""
    try:
        root = defused_ET.fromstring(xml_bytes)
    except Exception:  # malformed chart XML; skip chart extraction
        return None

    title_parts: list[str] = []
    for title_el in root.iter():
        if _local(title_el.tag) == "title":
            for node in title_el.iter():
                if _local(node.tag) in ("t", "v") and node.text and node.text.strip():
                    title_parts.append(node.text.strip())
            break

    categories: list[str] = []
    series_list: list[tuple[str, list[str]]] = []

    for ser in root.iter():
        if _local(ser.tag) != "ser":
            continue
        ser_name = ""
        ser_cats: list[str] = []
        ser_vals: list[str] = []

        for child in ser:
            lname = _local(child.tag)
            if lname == "tx":
                texts = [
                    n.text.strip()
                    for n in child.iter()
                    if _local(n.tag) in ("v", "t") and n.text and n.text.strip()
                ]
                ser_name = " ".join(texts)
            elif lname == "cat":
                ser_cats = [
                    n.text.strip()
                    for n in child.iter()
                    if _local(n.tag) == "v" and n.text is not None
                ]
            elif lname in ("val", "yVal"):
                ser_vals = [
                    n.text.strip()
                    for n in child.iter()
                    if _local(n.tag) == "v" and n.text is not None
                ]

        if ser_cats and not categories:
            categories = ser_cats
        if ser_name or ser_vals:
            series_list.append((ser_name or f"Series {len(series_list) + 1}", ser_vals))

    chart_title = " ".join(title_parts).strip()
    if not chart_title and not categories and not series_list:
        return None
    return PptxChartData(title=chart_title, categories=categories, series=series_list)


def parse_smartart_xml(xml_bytes: bytes) -> list[str]:
    """Extract ordered readable text nodes from ``ppt/diagrams/data*.xml``."""
    try:
        root = defused_ET.fromstring(xml_bytes)
    except Exception:  # malformed SmartArt XML; skip diagram text extraction
        return []

    nodes: list[str] = []
    seen: set[str] = set()
    for pt in root.iter():
        if _local(pt.tag) != "pt":
            continue
        pt_type = (pt.get("type") or "").lower()
        if pt_type in ("parTrans", "sibTrans", "pres"):
            continue
        texts = [
            n.text.strip()
            for n in pt.iter()
            if _local(n.tag) == "t" and n.text and n.text.strip()
        ]
        joined = " ".join(texts).strip()
        if joined and joined not in seen:
            seen.add(joined)
            nodes.append(joined)
    return nodes


def extract_pptx_charts_and_smartart(slide: Any) -> tuple[list[PptxChartData], list[list[str]]]:
    """Extract Charts and SmartArt text referenced by a python-pptx ``Slide``.

    Returns ``(charts, smartart_groups)`` by inspecting the slide part's XML
    relationships so both standard charts and SmartArt diagrams work even when
    ``python-pptx`` does not expose high-level SmartArt wrappers.
    """
    charts: list[PptxChartData] = []
    smartart_groups: list[list[str]] = []

    slide_part = getattr(slide, "part", None)
    rels = getattr(slide_part, "rels", None)
    if not rels:
        return charts, smartart_groups

    visited_parts: set[str] = set()
    for rel in rels.values():
        if getattr(rel, "is_external", False):
            continue
        reltype = (getattr(rel, "reltype", "") or "").lower()
        target_part = getattr(rel, "target_part", None)
        if target_part is None:
            continue
        partname = str(getattr(target_part, "partname", "") or "")
        if partname in visited_parts:
            continue
        blob = getattr(target_part, "blob", None)
        if not blob:
            continue

        if "chart" in reltype or "/charts/chart" in partname.lower():
            visited_parts.add(partname)
            parsed = parse_chart_xml(blob)
            if parsed is not None:
                charts.append(parsed)
        elif "diagramdata" in reltype or "/diagrams/data" in partname.lower():
            visited_parts.add(partname)
            items = parse_smartart_xml(blob)
            if items:
                smartart_groups.append(items)

    return charts, smartart_groups
