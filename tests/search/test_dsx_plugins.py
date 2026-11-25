"""
Tests for DSX search plugin system.
"""

import os
import tempfile
from pathlib import Path

import pytest

from atbcmder.plugins.dsx.base_dsx import BaseDSXPlugin
from atbcmder.plugins.dsx.plugin_manager import DSXPluginManager
from atbcmder.plugins.dsx.pdf_plugin import PDFPlugin
from atbcmder.plugins.dsx.office_plugin import OfficePlugin
from atbcmder.plugins.dsx.image_metadata import ImageMetadataPlugin
from atbcmder.plugins.dsx.source_ast import SourceASTPlugin


class TestBaseDSXPlugin:
    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            BaseDSXPlugin()


class TestPDFPlugin:
    def test_name(self):
        assert PDFPlugin().name() == "PDF"

    def test_can_handle_pdf(self):
        assert PDFPlugin().can_handle("doc.pdf") is True
        assert PDFPlugin().can_handle("doc.txt") is False

    def test_extract_content_not_pdf(self, tmp_path):
        f = tmp_path / "test.txt"
        f.write_text("hello")
        chunks = list(PDFPlugin().extract_content(str(f)))
        assert chunks == []


class TestOfficePlugin:
    def test_can_handle(self):
        assert OfficePlugin().can_handle("doc.docx") is True
        assert OfficePlugin().can_handle("data.xlsx") is True
        assert OfficePlugin().can_handle("doc.pdf") is False


class TestImageMetadataPlugin:
    def test_can_handle(self):
        assert ImageMetadataPlugin().can_handle("photo.jpg") is True
        assert ImageMetadataPlugin().can_handle("photo.png") is True
        assert ImageMetadataPlugin().can_handle("file.txt") is False


class TestSourceASTPlugin:
    def test_can_handle(self):
        assert SourceASTPlugin().can_handle("code.py") is True
        assert SourceASTPlugin().can_handle("code.js") is False

    def test_extract_from_python(self, tmp_path):
        f = tmp_path / "test.py"
        f.write_text('"""docstring."""\n\ndef foo():\n    pass\n')
        chunks = list(SourceASTPlugin().extract_content(str(f)))
        # Should find the function
        found = any("foo" in chunk for chunk in chunks)
        assert found is True


class TestDSXPluginManager:
    def test_discover_builtins(self):
        mgr = DSXPluginManager()
        plugins = mgr.discover()
        names = [p.name() for p in plugins]
        assert "Source AST" in names  # SourceASTPlugin always works (no deps)

    def test_list_plugins(self):
        mgr = DSXPluginManager()
        mgr.discover()
        plugins = mgr.list_plugins()
        assert len(plugins) >= 1

    def test_get_plugin_for_py(self):
        mgr = DSXPluginManager()
        mgr.discover()
        plugin = mgr.get_plugin_for("test.py")
        assert plugin is not None
        assert plugin.name() == "Source AST"

    def test_search_in_file(self, tmp_path):
        f = tmp_path / "code.py"
        f.write_text('def my_function():\n    """A great function"""\n    pass\n')

        mgr = DSXPluginManager()
        mgr.discover()
        matches = mgr.search_in_file(str(f), "my_function")
        assert len(matches) > 0

    def test_search_no_plugin(self):
        mgr = DSXPluginManager()
        mgr.discover()
        assert mgr.search_in_file("unknown.xyz", "query") == []