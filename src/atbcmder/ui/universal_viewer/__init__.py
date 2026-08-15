from .dialog import UniversalViewerDialog
from .base_panel import BaseViewerPanel
from .text_panel import TextPanel
from .media_panel import MediaPanel
from .document_panel import DocumentPanel
from .data_panel import DataPanel
from .pdf_panel import PdfPanel
from .epub_panel import EpubPanel
from .code_viewer import CodeViewerWidget
from .highlighter_pygments import PygmentsHighlighter
from .search_bar import ViewerSearchBar
from .status_bar import ViewerStatusBar
from .tail_watcher import FileTailWatcher
from .file_navigator import ViewerFileNavigator

__all__ = [
    "UniversalViewerDialog",
    "BaseViewerPanel",
    "TextPanel",
    "MediaPanel",
    "DocumentPanel",
    "DataPanel",
    "PdfPanel",
    "EpubPanel",
    "CodeViewerWidget",
    "PygmentsHighlighter",
    "ViewerSearchBar",
    "ViewerStatusBar",
    "FileTailWatcher",
    "ViewerFileNavigator",
]



