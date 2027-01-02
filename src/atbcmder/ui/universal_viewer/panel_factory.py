"""Map registry :class:`PanelId` values to lazily imported viewer panel classes.

Shared by ``UniversalViewerDialog`` and ``QuickViewContainer`` so both pick the
same panel, apply the same size caps, and degrade the same way.
"""
from __future__ import annotations

import importlib
import logging
import os
from typing import Literal

from atbcmder.core import office_bridge
from atbcmder.core.file_type_registry import (
    PanelId,
    ViewerResolution,
    UNCAPPED_EXTENSIONS,
    max_render_size,
    panel_for_extension,
    resolve_viewer_panel,
)

from .base_panel import BaseViewerPanel
from .text_panel import TextPanel

#: Where the panel is shown; Quick View keeps the lightweight Office panels.
ViewerContext = Literal["viewer", "quickview"]

_log = logging.getLogger(__name__)

_PANEL_MODULES: dict[PanelId, tuple[str, str]] = {
    PanelId.IMAGE: ("image_panel", "ImagePanel"),
    PanelId.MEDIA: ("media_panel", "MediaPanel"),
    PanelId.PDF: ("pdf_panel", "PdfPanel"),
    PanelId.DOCUMENT: ("document_panel", "DocumentPanel"),
    PanelId.SPREADSHEET: ("spreadsheet_panel", "SpreadsheetPanel"),
    PanelId.PRESENTATION: ("presentation_panel", "PresentationPanel"),
    PanelId.MARKDOWN: ("markdown_panel", "MarkdownPanel"),
    PanelId.DATA: ("data_panel", "DataPanel"),
    PanelId.SQLITE: ("sqlite_panel", "SqlitePanel"),
    PanelId.ARCHIVE: ("archive_panel", "ArchiveInspectorPanel"),
    PanelId.EMAIL: ("email_panel", "EmailPanel"),
    PanelId.MAILBOX: ("mailbox_panel", "MailboxPanel"),
    PanelId.COMIC: ("comic_panel", "ComicPanel"),
    PanelId.FONT: ("font_panel", "FontPanel"),
    PanelId.NOTEBOOK: ("notebook_panel", "NotebookPanel"),
    PanelId.CERTIFICATE: ("certificate_panel", "CertificatePanel"),
    PanelId.DIFF: ("diff_panel", "DiffPanel"),
    PanelId.HAR: ("har_panel", "HarPanel"),
    PanelId.TORRENT: ("torrent_panel", "TorrentPanel"),
    PanelId.ARRAY: ("array_panel", "ArrayPanel"),
    PanelId.MODEL_HEADER: ("model_header_panel", "ModelHeaderPanel"),
    PanelId.BYTECODE: ("bytecode_panel", "BytecodePanel"),
    PanelId.GEO: ("geo_panel", "GeoPanel"),
    PanelId.CALENDAR: ("people_panel", "CalendarPanel"),
    PanelId.CONTACT: ("people_panel", "ContactPanel"),
    PanelId.SUBTITLE: ("subtitle_panel", "SubtitlePanel"),
    PanelId.EXECUTABLE: ("executable_panel", "ExecutablePanel"),
    PanelId.DATASET: ("dataset_panel", "DatasetPanel"),
    PanelId.MESH: ("mesh_panel", "MeshPanel"),
}


def panel_class(panel_id: PanelId) -> type[BaseViewerPanel]:
    """Import and return the panel class for *panel_id*; TextPanel if it cannot load."""
    if panel_id is PanelId.TEXT:
        return TextPanel
    if panel_id is PanelId.EPUB:
        from .epub_panel import get_epub_panel_class
        return get_epub_panel_class()
    if panel_id is PanelId.PDF:
        try:
            from PySide6.QtPdfWidgets import QPdfView  # noqa: F401
        except ImportError:
            return TextPanel
    mod_name, cls_name = _PANEL_MODULES[panel_id]
    try:
        module = importlib.import_module(f".{mod_name}", __package__)
    except ImportError:
        _log.exception("Viewer panel module %s failed to import", mod_name)
        return TextPanel
    return getattr(module, cls_name)


def panel_class_for_extension(ext: str) -> type[BaseViewerPanel]:
    """Panel class chosen from the extension alone (no content sniffing)."""
    return panel_class(panel_for_extension(ext) or PanelId.TEXT)


def apply_size_cap(cls: type[BaseViewerPanel], panel_id: PanelId, filepath: str) -> type[BaseViewerPanel]:
    """Swap *cls* for TextPanel when *filepath* exceeds the panel's render cap."""
    if os.path.splitext(filepath)[1].lower() in UNCAPPED_EXTENSIONS:
        return cls
    limit = getattr(cls, "MAX_RENDER_SIZE", None) or max_render_size(panel_id)
    if limit is not None:
        try:
            if os.path.getsize(filepath) > limit:
                return TextPanel
        except OSError:
            pass  # missing/unreadable: let the panel report it
    return cls


def panel_class_for_resolution(
    resolution: ViewerResolution, filepath: str, *, context: ViewerContext = "viewer"
) -> type[BaseViewerPanel]:
    """Panel class for an already resolved *filepath*, honouring size caps.

    Only the standalone viewer uses the ATBOffice engine. Files it cannot read, and
    files too large for it, go to the older Office panels.
    """
    if context == "viewer" and office_bridge.can_view(filepath):
        from .office_panel import OfficeViewerPanel
        return OfficeViewerPanel
    return apply_size_cap(panel_class(resolution.panel), resolution.panel, filepath)


def panel_class_for_file(filepath: str, *, context: ViewerContext = "viewer") -> type[BaseViewerPanel]:
    """Panel class for *filepath*, sniffing ambiguous files and honouring size caps."""
    return panel_class_for_resolution(resolve_viewer_panel(filepath), filepath, context=context)
