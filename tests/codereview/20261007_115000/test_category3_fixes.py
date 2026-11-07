"""
tests/codereview/20261007_115000/test_category3_fixes.py
Unit tests verifying Category 3 memory optimizations:
- Lazy panel resolution in UniversalViewerDialog and universal_viewer package
- Vector symbol icon caching and clear_symbol_icon_cache
- Extensionless/bundle file path icon caching in fs_model
- WebEngine conditional gating
"""
import sys
from pathlib import Path
from PySide6.QtGui import QIcon, QColor

from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
from atbcmder.ui.universal_viewer.text_panel import TextPanel
from atbcmder.ui.icons import get_symbol_icon, clear_symbol_icon_cache, _symbol_icon_cache
from atbcmder.core.fs_model import FileEntry, _icon_for_entry, _path_icon_cache, _icon_cache_clear


def test_universal_viewer_package_lazy_loading():
    """Verify that universal_viewer exports can be accessed lazily without error."""
    import atbcmder.ui.universal_viewer as uv
    
    # Access exported attributes via PEP 562 __getattr__
    text_cls = getattr(uv, "TextPanel")
    assert text_cls is TextPanel
    
    dlg_cls = getattr(uv, "UniversalViewerDialog")
    assert dlg_cls is UniversalViewerDialog


def test_panel_class_for_ext_lazy_resolution(tmp_path):
    """Verify that _panel_class_for_ext resolves panel classes on demand."""
    dlg = UniversalViewerDialog.__new__(UniversalViewerDialog)
    
    # Text file
    txt_cls = dlg._panel_class_for_ext(".txt")
    assert txt_cls.__name__ == "TextPanel"
    
    # Image file
    img_cls = dlg._panel_class_for_ext(".png")
    assert img_cls.__name__ == "ImagePanel"
    
    # Markdown file
    md_cls = dlg._panel_class_for_ext(".md")
    assert md_cls.__name__ == "MarkdownPanel"
    
    # Data file
    data_cls = dlg._panel_class_for_ext(".json")
    assert data_cls.__name__ == "DataPanel"

    # Verify .psd maps to ImagePanel
    psd_cls = dlg._panel_class_for_ext(".psd")
    assert psd_cls.__name__ == "ImagePanel"

    # Verify media formats map to MediaPanel
    for ext in [".ts", ".mp2", ".flv", ".opus", ".ape", ".aiff"]:
        media_cls = dlg._panel_class_for_ext(ext)
        assert media_cls.__name__ == "MediaPanel", f"Expected MediaPanel for {ext}, got {media_cls}"


def test_symbol_icon_caching(qapp):
    """Verify get_symbol_icon caches QIcon instances and clear_symbol_icon_cache clears it."""
    clear_symbol_icon_cache()
    assert len(_symbol_icon_cache) == 0
    
    # First call creates and caches icon
    icon1 = get_symbol_icon("home", size=32)
    assert isinstance(icon1, QIcon)
    assert len(_symbol_icon_cache) == 1
    
    # Second call returns identical cached icon
    icon2 = get_symbol_icon("home", size=32)
    assert icon1 is icon2
    
    # Different size creates a separate cache entry
    icon3 = get_symbol_icon("home", size=16)
    assert len(_symbol_icon_cache) == 2
    
    # Clearing cache works
    clear_symbol_icon_cache()
    assert len(_symbol_icon_cache) == 0


def test_fs_model_path_icon_caching(tmp_path, qapp):
    """Verify _icon_for_entry caches icons for extensionless files by path."""
    _icon_cache_clear()
    
    # Create an extensionless file (e.g. Makefile or executable)
    makefile = tmp_path / "Makefile"
    makefile.write_text("all:\n\techo test\n")
    
    entry = FileEntry(filepath=str(makefile))
    assert entry.ext == ""
    
    # Before calling _icon_for_entry, path should not be cached
    assert _path_icon_cache.get(str(makefile)) is None
    
    # Call _icon_for_entry
    ic1 = _icon_for_entry(entry)
    assert isinstance(ic1, QIcon)
    
    # Now path should be cached in the per-path icon cache
    cached_ic = _path_icon_cache.get(str(makefile))
    assert cached_ic is not None
    assert cached_ic is ic1
