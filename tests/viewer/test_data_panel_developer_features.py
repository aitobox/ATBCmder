"""Tests for DataPanel developer features: background parsing worker, lazy node expansion,
explicit truncation banner, Tree/Raw Source toggle, UTF-8 BOM, multi-document YAML,
JSONL/NDJSON routing & parsing, JSONPath/XPath & subtree copy, type coloring, and match counts.
"""
from __future__ import annotations

import json
import plistlib
from pathlib import Path

from PySide6.QtCore import Qt

from atbcmder.core.file_type_registry import PanelId, resolve_viewer_panel
from atbcmder.core.i18n import change_language
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.ui.universal_viewer.code_viewer import CodeViewerWidget
from atbcmder.ui.universal_viewer.data_panel import DataPanel
from atbcmder.ui.universal_viewer.data_parser import format_jsonpath, format_xpath
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

TIMEOUT_MS = 8000


def test_file_type_registry_routes_jsonl_and_ndjson_to_data(tmp_path: Path):
    for name in ("events.jsonl", "stream.ndjson"):
        p = tmp_path / name
        p.write_text('{"id": 1}\n{"id": 2}\n', encoding="utf-8")
        res = resolve_viewer_panel(str(p))
        assert res.panel is PanelId.DATA
        assert res.viewable is True


def test_jsonpath_and_xpath_formatting_edge_cases():
    assert format_jsonpath(()) == "$"
    assert format_jsonpath(("server", "port")) == "$.server.port"
    assert format_jsonpath(("a.b", 0, "user name")) == "$['a.b'][0]['user name']"
    assert format_jsonpath(("it's", "x\\y")) == "$['it\\'s']['x\\\\y']"

    assert format_xpath(("root", "title")) == "/root/title"
    assert format_xpath(("root", "item", 1, "@id")) == "/root/item[2]/@id"
    assert format_xpath(("root", "item", 0, "#text")) == "/root/item[1]/text()"


def test_data_panel_jsonl_ndjson_and_utf8_bom_across_formats(tmp_path: Path, qtbot):
    bom = "\ufeff"

    # 1. JSONL with UTF-8 BOM
    jsonl_file = tmp_path / "records.jsonl"
    jsonl_file.write_text(bom + '{"id": 1, "ok": true}\n\n{"id": 2, "ok": null}\n', encoding="utf-8")
    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.load(str(jsonl_file))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 2
    assert panel.tree.topLevelItem(0).text(0) == "[0]"
    assert panel.tree.topLevelItem(1).child(1).text(1) == "null"

    # 2. Dialog routes .ndjson to DataPanel
    ndjson_file = tmp_path / "records.ndjson"
    ndjson_file.write_text('{"a": 1}\n{"a": 2}\n', encoding="utf-8")
    dlg = UniversalViewerDialog(str(ndjson_file))
    qtbot.addWidget(dlg)
    assert isinstance(dlg.stack.currentWidget(), DataPanel)
    dlg.close()

    # 3. JSON, TOML, YAML, XML with UTF-8 BOM
    json_bom = tmp_path / "bom.json"
    json_bom.write_text(bom + '{"k": "v"}', encoding="utf-8")
    panel.load(str(json_bom))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItem(0).text(1) == "v"

    toml_bom = tmp_path / "bom.toml"
    toml_bom.write_text(bom + 'title = "demo"\n', encoding="utf-8")
    panel.load(str(toml_bom))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItem(0).text(1) == "demo"

    xml_bom = tmp_path / "bom.xml"
    xml_bom.write_text(bom + "<root><name>ok</name></root>", encoding="utf-8")
    panel.load(str(xml_bom))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItem(0).text(0) == "root"

    panel.cleanup()


def test_data_panel_multi_document_yaml(tmp_path: Path, qtbot):
    yaml_file = tmp_path / "k8s.yaml"
    yaml_file.write_text(
        "\ufeff---\nkind: ConfigMap\nmetadata:\n  name: app-cfg\n"
        "---\nkind: Service\nmetadata:\n  name: app-svc\n",
        encoding="utf-8",
    )

    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.load(str(yaml_file))
    assert panel.error_banner.isHidden()
    assert panel.tree.topLevelItemCount() == 2
    assert panel.tree.topLevelItem(0).text(0) == "Document 1"
    assert panel.tree.topLevelItem(1).text(0) == "Document 2"
    panel.cleanup()


def test_data_panel_async_worker_lazy_expansion_and_truncation_banner(
    tmp_path: Path, qtbot, monkeypatch
):
    nested = {
        "level1": {
            "level2": {
                "level3_leaf": "deep_value",
                "level3_num": 99,
            }
        }
    }
    p = tmp_path / "deep.json"
    p.write_text(json.dumps(nested), encoding="utf-8")

    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.show()

    # Force background worker path
    panel.load(str(p), async_load=True)
    qtbot.waitUntil(lambda: panel.tree.topLevelItemCount() == 1, timeout=TIMEOUT_MS)
    assert panel.error_banner.isHidden()

    # Depth 2 ("level2") should be lazily deferred with a single placeholder until expanded
    lvl1 = panel.tree.topLevelItem(0)
    lvl2 = lvl1.child(0)
    assert lvl2.text(0) == "level2"
    assert lvl2.childCount() == 1
    assert lvl2.child(0).text(0) != "level3_leaf"

    # Expanding lvl2 populates its children lazily
    lvl2.setExpanded(True)
    qtbot.waitUntil(lambda: lvl2.childCount() == 2, timeout=2000)
    assert lvl2.child(0).text(0) == "level3_leaf"
    assert lvl2.child(0).text(1) == "deep_value"

    # Verify truncation indicator banner appears when capped
    monkeypatch.setattr(DataPanel, "MAX_PREVIEW_ITEMS", 5)
    wide = tmp_path / "wide.json"
    wide.write_text(json.dumps({f"k{i}": i for i in range(20)}), encoding="utf-8")
    panel.load(str(wide), async_load=True)
    qtbot.waitUntil(lambda: panel.tree.topLevelItemCount() == 6, timeout=TIMEOUT_MS)
    assert panel._truncated is True
    assert panel.truncation_banner.isVisible() is True

    panel.cleanup()
    assert panel.truncation_banner.isHidden() is True


def test_data_panel_raw_source_toggle_paths_subtree_colors_and_filter_counts(tmp_path: Path, qtbot):
    data = {
        "a.b": [{"name": "alpha", "count": 42, "flag": True, "empty": None}],
        "other": "beta",
    }
    json_file = tmp_path / "complex.json"
    json_file.write_text(json.dumps(data), encoding="utf-8")

    panel = DataPanel()
    qtbot.addWidget(panel)
    panel.show()
    panel.load(str(json_file))

    # Expand lazy container and verify JSONPath + Subtree copy
    ab_item = panel.tree.topLevelItem(0)
    arr0 = ab_item.child(0)
    arr0.setExpanded(True)
    qtbot.waitUntil(lambda: arr0.childCount() == 4, timeout=2000)

    name_item = arr0.child(0)
    count_item = arr0.child(1)
    flag_item = arr0.child(2)
    empty_item = arr0.child(3)

    assert panel.get_item_jsonpath(name_item) == "$['a.b'][0].name"
    subtree = json.loads(panel.get_item_subtree_text(arr0))
    assert subtree == {"name": "alpha", "count": 42, "flag": True, "empty": None}

    # Distinct type colors for string, number, bool, null
    colors = {
        name_item.foreground(1).color().name(),
        count_item.foreground(1).color().name(),
        flag_item.foreground(1).color().name(),
        empty_item.foreground(1).color().name(),
    }
    assert len(colors) == 4

    # Filter match count display
    panel.filter_edit.setText("alpha")
    assert panel.filter_count_label.isVisible() is True
    assert "1" in panel.filter_count_label.text()
    panel.filter_edit.clear()
    assert panel.filter_count_label.isHidden() is True

    # Toggle Raw Source view -> CodeViewerWidget with pretty-printed JSON & syntax highlighting
    panel.toggle_raw_view(True)
    assert panel.is_raw_view is True
    assert panel.view_stack.currentIndex() == 1
    assert isinstance(panel.raw_viewer, CodeViewerWidget)
    assert '"a.b"' in panel.raw_viewer.toPlainText()
    assert panel.raw_highlighter.current_language == "json"

    # Toggle back to Tree View
    panel.toggle_raw_view(False)
    assert panel.view_stack.currentIndex() == 0

    # XML XPath + Raw Source binary Plist -> XML
    xml_file = tmp_path / "doc.xml"
    xml_file.write_text('<root><item id="a">one</item><item id="b">two</item></root>', encoding="utf-8")
    panel.load(str(xml_file))
    root_item = panel.tree.topLevelItem(0)
    items_node = root_item.child(0)
    items_node.setExpanded(True)
    qtbot.waitUntil(lambda: items_node.childCount() == 2, timeout=2000)
    second_item = items_node.child(1)
    second_item.setExpanded(True)
    qtbot.waitUntil(lambda: second_item.childCount() == 2, timeout=2000)
    assert panel.get_item_xpath(second_item.child(0)) == "/root/item[2]/@id"
    assert panel.get_item_xpath(second_item.child(1)) == "/root/item[2]/text()"

    # Binary plist pretty-prints as XML in Raw Source
    bplist_file = tmp_path / "bin.plist"
    with open(bplist_file, "wb") as fh:
        plistlib.dump({"Bundle": "ATBCmder"}, fh, fmt=plistlib.FMT_BINARY)
    panel.load(str(bplist_file))
    panel.toggle_raw_view(True)
    assert "<plist" in panel.raw_viewer.toPlainText()
    assert "ATBCmder" in panel.raw_viewer.toPlainText()

    # Theme switch + zh_CN i18n check
    tm = ThemeManager.instance()
    try:
        tm.apply("dark")
        change_language("zh_CN")
        panel.retranslate_ui()
        assert panel.btn_toggle_view.text() == "树视图"
        panel.toggle_raw_view(False)
        assert panel.btn_toggle_view.text() == "原始源码"
    finally:
        change_language("en")
        tm.apply("stylish")
        panel.cleanup()
