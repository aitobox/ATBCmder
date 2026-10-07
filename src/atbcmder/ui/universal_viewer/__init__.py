import importlib
from typing import Any

# Fast exported symbol map for lazy loading
_LAZY_EXPORTS: dict[str, str] = {
    "UniversalViewerDialog": ".dialog",
    "BaseViewerPanel": ".base_panel",
    "CenteredFooterBar": ".footer_bar",
    "TextPanel": ".text_panel",
    "ImagePanel": ".image_panel",
    "MediaPanel": ".media_panel",
    "DocumentPanel": ".document_panel",
    "SpreadsheetPanel": ".spreadsheet_panel",
    "PresentationPanel": ".presentation_panel",
    "DataPanel": ".data_panel",
    "SqlitePanel": ".sqlite_panel",
    "MarkdownPanel": ".markdown_panel",
    "ArchiveInspectorPanel": ".archive_panel",
    "FontPanel": ".font_panel",
    "EmailPanel": ".email_panel",
    "NotebookPanel": ".notebook_panel",
    "PdfPanel": ".pdf_panel",
    "PdfPasswordDialog": ".pdf_password_dialog",
    "PdfPropertiesDialog": ".pdf_properties_dialog",
    "PdfThumbnailList": ".pdf_thumbnail_list",
    "EpubPanel": ".epub_panel",
    "SimpleEpubPanel": ".epub_panel",
    "get_epub_panel_class": ".epub_panel",
    "CodeViewerWidget": ".code_viewer",
    "PygmentsHighlighter": ".highlighter_pygments",
    "ViewerSearchBar": ".search_bar",
    "ViewerStatusBar": ".status_bar",
    "FileTailWatcher": ".tail_watcher",
    "ViewerFileNavigator": ".file_navigator",
}

__all__ = list(_LAZY_EXPORTS.keys())


def __getattr__(name: str) -> Any:
    if name in _LAZY_EXPORTS:
        module = importlib.import_module(_LAZY_EXPORTS[name], __package__)
        val = getattr(module, name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals().keys()) + __all__)




