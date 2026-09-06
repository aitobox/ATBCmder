"""Unit tests for DataPanel (JSON, TOML, XML, Plist) in Universal Viewer."""
from __future__ import annotations

import json
import os
import plistlib
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_data_panel_json(tmp_path, qapp: QApplication):
    json_file = tmp_path / "sample.json"
    data = {
        "app": "ATBCmder",
        "version": 1.5,
        "active": True,
        "plugins": ["git", "terminal"],
        "server": {"port": 8080, "host": "127.0.0.1"},
    }
    json_file.write_text(json.dumps(data), encoding="utf-8")

    panel = DataPanel()
    panel.load(str(json_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    # Verify root count and items
    root = panel.tree.invisibleRootItem()
    assert root.childCount() == 5

    # Filter test
    panel.filter_edit.setText("8080")
    # server node should be visible and expanded
    server_item = None
    for i in range(root.childCount()):
        if root.child(i).text(0) == "server":
            server_item = root.child(i)
            break
    assert server_item is not None
    assert not server_item.isHidden()
    panel.filter_edit.setText("")

    panel.cleanup()
    panel.deleteLater()


def test_data_panel_toml(tmp_path, qapp: QApplication):
    toml_file = tmp_path / "config.toml"
    content = """[package]
name = "atbcmder"
version = "1.0.0"

[database]
ports = [8000, 8001]
enabled = false
"""
    toml_file.write_text(content, encoding="utf-8")

    panel = DataPanel()
    panel.load(str(toml_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    root = panel.tree.invisibleRootItem()
    assert root.childCount() == 2
    panel.cleanup()
    panel.deleteLater()


def test_data_panel_yaml(tmp_path, qapp: QApplication):
    yaml_file = tmp_path / "config.yaml"
    content = """
app: ATBCmder
version: 1.6.2
database:
  host: localhost
  port: 5432
features:
  - markdown
  - viewer
"""
    yaml_file.write_text(content, encoding="utf-8")

    panel = DataPanel()
    panel.load(str(yaml_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    root = panel.tree.invisibleRootItem()
    assert root.childCount() == 4
    panel.cleanup()
    panel.deleteLater()


def test_data_panel_xml(tmp_path, qapp: QApplication):
    xml_file = tmp_path / "data.xml"
    content = """<?xml version="1.0" encoding="utf-8"?>
<root id="123">
    <title>Test XML</title>
    <item count="5">Value</item>
</root>
"""
    xml_file.write_text(content, encoding="utf-8")

    panel = DataPanel()
    panel.load(str(xml_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    root = panel.tree.invisibleRootItem()
    assert root.childCount() == 1
    assert root.child(0).text(0) == "root"
    panel.cleanup()
    panel.deleteLater()


def test_data_panel_plist(tmp_path, qapp: QApplication):
    plist_file = tmp_path / "info.plist"
    plist_data = {"CFBundleName": "ATBCmder", "CFBundleVersion": "1.0"}
    with open(plist_file, "wb") as f:
        plistlib.dump(plist_data, f)

    panel = DataPanel()
    panel.load(str(plist_file))
    assert panel.is_loaded is True
    assert panel.error_banner.isHidden()

    root = panel.tree.invisibleRootItem()
    assert root.childCount() == 2
    panel.cleanup()
    panel.deleteLater()


def test_data_panel_invalid_syntax(tmp_path, qapp: QApplication):
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{ unclosed json: ", encoding="utf-8")

    panel = DataPanel()
    panel.load(str(bad_file))
    assert not panel.error_banner.isHidden()
    panel.cleanup()
    panel.deleteLater()


def test_dialog_routes_toml_xml(tmp_path, qapp: QApplication):
    toml_file = tmp_path / "tool.toml"
    toml_file.write_text("key = 'value'", encoding="utf-8")
    dlg = UniversalViewerDialog(str(toml_file))
    assert isinstance(dlg.stack.currentWidget(), DataPanel)
    dlg.close()
    dlg.deleteLater()

    xml_file = tmp_path / "doc.xml"
    xml_file.write_text("<doc/>", encoding="utf-8")
    dlg2 = UniversalViewerDialog(str(xml_file))
    assert isinstance(dlg2.stack.currentWidget(), DataPanel)
    dlg2.close()
    dlg2.deleteLater()
