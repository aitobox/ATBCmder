"""Tests for DiskAnalyzePanel, synchronized TreemapWidget, and context menu hooks."""

import os
from unittest.mock import patch
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QMenu, QMessageBox

from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree
from atbcmder.ui.system_tools.treemap_widget import TreemapWidget
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel, DiskTreeModel


def test_disk_analyze_panel_populate(qapp):
    """Verify DiskAnalyzePanel populates tree and treemap from AnalyzeTree."""
    panel = DiskAnalyzePanel(target_path="/tmp")
    tree = AnalyzeTree(
        root="/tmp",
        total_bytes=1000,
        nodes=[AnalyzeNode(path="/tmp/a.txt", bytes=600, children=[], is_file=True)],
        insights=["Top folder: a.txt"],
    )
    panel.set_tree_data(tree)
    assert panel.tree_view.model() is not None
    assert panel.tree_view.model().rowCount() == 1
    assert panel.treemap_widget is not None
    assert len(panel.treemap_widget.items) == 1
    assert "Top folder: a.txt" in panel.insights_widget.toPlainText()


def test_treemap_deferred_total_bytes(qapp):
    """Verify deferred Task 7 fix: TreemapWidget retains tree.total_bytes."""
    widget = TreemapWidget()
    tree = AnalyzeTree(
        root="/test",
        total_bytes=5000,
        nodes=[AnalyzeNode(path="/test/sub", bytes=1000, is_file=False)],
    )
    widget.set_tree(tree)
    assert widget.total_bytes == 5000


def test_disk_tree_model_columns_and_sorting(qapp):
    """Verify DiskTreeModel columns, hierarchy, and size sorting."""
    node1 = AnalyzeNode(path="/root/small.txt", bytes=200, is_file=True)
    node2 = AnalyzeNode(
        path="/root/large_dir",
        bytes=800,
        is_file=False,
        children=[
            AnalyzeNode(path="/root/large_dir/inner.dat", bytes=800, is_file=True)
        ],
    )
    tree = AnalyzeTree(root="/root", total_bytes=1000, nodes=[node1, node2])

    model = DiskTreeModel()
    model.set_tree(tree)

    assert model.columnCount() == 3
    assert model.rowCount() == 2

    # Should sort descending by size by default: large_dir first (row 0), small.txt second (row 1)
    idx0 = model.index(0, 0)
    idx1 = model.index(1, 0)
    assert model.data(idx0, Qt.ItemDataRole.DisplayRole) == "large_dir"
    assert model.data(idx1, Qt.ItemDataRole.DisplayRole) == "small.txt"

    # Check child count for large_dir
    assert model.rowCount(idx0) == 1
    child_idx = model.index(0, 0, idx0)
    assert model.data(child_idx, Qt.ItemDataRole.DisplayRole) == "inner.dat"


def test_disk_analyze_panel_selection_sync(qapp):
    """Verify synchronized selection between tree_view and treemap_widget."""
    panel = DiskAnalyzePanel(target_path="/root")
    tree = AnalyzeTree(
        root="/root",
        total_bytes=1000,
        nodes=[
            AnalyzeNode(path="/root/file_a.txt", bytes=400, is_file=True),
            AnalyzeNode(path="/root/file_b.txt", bytes=600, is_file=True),
        ],
    )
    panel.set_tree_data(tree)

    # 1. Select in tree -> updates treemap
    model = panel.tree_view.model()
    # file_b is 600 bytes, so sorted first at row 0
    idx_b = model.index(0, 0)
    panel.tree_view.setCurrentIndex(idx_b)
    assert panel.treemap_widget.selected_path == "/root/file_b.txt"

    # 2. Select in treemap -> updates tree_view
    panel.treemap_widget.select_path("/root/file_a.txt")
    panel.treemap_widget.node_selected.emit("/root/file_a.txt")
    current = panel.tree_view.currentIndex()
    assert current.isValid()
    assert model.data(current, Qt.ItemDataRole.DisplayRole) == "file_a.txt"


def test_disk_analyze_panel_actions_and_signals(qapp, monkeypatch):
    """Verify Action buttons (Finder, Trash, Open in Panel) and signal emission."""
    monkeypatch.setattr("sys.platform", "darwin")  # the button's "open -R" path
    panel = DiskAnalyzePanel(target_path="/tmp")
    tree = AnalyzeTree(
        root="/tmp",
        total_bytes=500,
        nodes=[AnalyzeNode(path="/tmp/target.log", bytes=500, is_file=True)],
    )
    panel.set_tree_data(tree)

    # Select target.log
    model = panel.tree_view.model()
    idx = model.index(0, 0)
    panel.tree_view.setCurrentIndex(idx)

    # Test open_in_panel_requested signal
    emitted_paths = []
    panel.open_in_panel_requested.connect(emitted_paths.append)
    panel.btn_open_in_panel.click()
    assert emitted_paths == ["/tmp/target.log"]

    # Test Reveal in Finder button triggers subprocess or platform open
    with patch("subprocess.Popen") as mock_subproc:
        panel.btn_reveal_finder.click()
        assert mock_subproc.called

    # Test Move to Trash button with confirmation
    from PySide6.QtWidgets import QMessageBox
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
         patch("os.path.lexists", return_value=True), \
         patch("atbcmder.platform.macos.send_to_trash") as mock_trash:
        panel.btn_move_trash.click()
        # Trashing runs on a DeleteWorker (issue #202); wait for it inside the patch.
        assert panel._trash_worker.wait(5000)
        qapp.processEvents()
        mock_trash.assert_called_once_with("/tmp/target.log")


def test_disk_analyze_panel_bridge_integration(qapp, tmp_path):
    """Verify DiskAnalyzePanel triggers AtbSysBridge.run_analyze and handles analyze_ready."""
    test_dir = tmp_path / "test_dir"
    test_dir.mkdir()
    target_str = str(test_dir)

    panel = DiskAnalyzePanel(target_path=str(tmp_path))
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_analyze", return_value=True) as mock_run:
        panel.start_analyze(target_str)
        mock_run.assert_called_once_with(target_str)
        assert panel.progress_bar.isVisible() or panel.progress_bar.maximum() == 0

    # Simulate analyze_ready signal
    tree = AnalyzeTree(
        root=target_str,
        total_bytes=2048,
        nodes=[AnalyzeNode(path=os.path.join(target_str, "file.bin"), bytes=2048, is_file=True)],
    )
    from atbcmder.core.atbsys.bridge import AtbSysBridge
    AtbSysBridge.instance().analyze_ready.emit(tree)

    assert panel.tree_view.model().rowCount() == 1
    assert panel.path_bar.text() == target_str


def test_file_panel_context_menu_analyze_action(qapp, tmp_path):
    """Verify FilePanel context menu contains 'Analyze Disk Usage...' for directory."""
    from atbcmder.ui.file_panel import FilePanel

    sub_dir = tmp_path / "my_folder"
    sub_dir.mkdir()

    panel = FilePanel(initial_path=str(tmp_path))
    with patch.object(QMenu, "exec"):
        menu = panel._show_context_menu(QPoint(0, 0), background=False, target_path=str(sub_dir), exec_menu=False)
    assert menu is not None

    actions = [a.text().replace("&", "") for a in menu.actions()]
    assert any("Analyze Disk Usage" in a for a in actions)



def test_main_window_disk_analyzer_menu(qapp):
    """Verify MainWindow contains Disk Usage Analyzer in Tools menu and cmd_DiskUsageAnalyzer."""
    from atbcmder.ui.main_window import MainWindow

    window = MainWindow()
    tools_actions = [a.text().replace("&", "") for a in window.tools_menu.actions()]
    assert any("Disk Usage Analyzer" in a for a in tools_actions)

    with patch.object(window, "_open_disk_analyze_panel") as mock_open:
        window.cmd_DiskUsageAnalyzer()
        assert mock_open.called
    window.close()


def test_disk_analyze_panel_export_csv_and_txt(qapp, tmp_path):
    """Verify exporting disk analysis tree to CSV and TXT files."""
    panel = DiskAnalyzePanel(target_path=str(tmp_path))
    assert panel.btn_export.isEnabled() is False

    child1 = AnalyzeNode(path=str(tmp_path / "doc.txt"), bytes=1024, is_file=True)
    child2 = AnalyzeNode(path=str(tmp_path / "sub"), bytes=4096, is_file=False)
    tree = AnalyzeTree(
        root=str(tmp_path),
        total_bytes=5120,
        nodes=[child1, child2],
        insights=["Found large files in sub"],
    )

    panel.set_tree_data(tree)
    assert panel.btn_export.isEnabled() is True

    # 1. Export CSV
    csv_file = tmp_path / "report.csv"
    panel.export_to_csv(str(csv_file))
    assert csv_file.exists()
    content = csv_file.read_text(encoding="utf-8")
    assert "Path,Name,Type,Size (Bytes),Human Size,Percentage,Item Count" in content
    assert "doc.txt" in content
    assert "1024" in content
    assert "sub" in content

    # 2. Export TXT
    txt_file = tmp_path / "report.txt"
    panel.export_to_txt(str(txt_file))
    assert txt_file.exists()
    txt_content = txt_file.read_text(encoding="utf-8")
    assert "ATBCmder Disk Usage Analysis Report" in txt_content
    assert "Found large files in sub" in txt_content
    assert "doc.txt" in txt_content

    panel.close()


def test_disk_analyze_panel_relative_path_normalization(qapp, tmp_path):
    """Verify nodes with relative or basename paths are converted to absolute paths."""
    panel = DiskAnalyzePanel(target_path=str(tmp_path))
    # Nodes with relative paths like those previously returned by Go bridge
    rel_node = AnalyzeNode(
        path="folder1",
        bytes=2000,
        is_file=False,
        children=[
            AnalyzeNode(path="file2.txt", bytes=1000, is_file=True)
        ]
    )
    tree = AnalyzeTree(root=str(tmp_path), total_bytes=2000, nodes=[rel_node])
    panel.set_tree_data(tree)

    assert rel_node.path == str(tmp_path / "folder1")
    assert rel_node.children[0].path == str(tmp_path / "folder1" / "file2.txt")
    panel.close()


def test_disk_analyze_panel_action_buttons_with_real_paths(qapp, tmp_path, monkeypatch):
    """Verify get_selected_path, _on_reveal_finder, _on_move_to_trash, and _on_open_in_panel."""
    monkeypatch.setattr("sys.platform", "darwin")  # the button's "open -R" path
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello world")

    panel = DiskAnalyzePanel(target_path=str(tmp_path))
    node = AnalyzeNode(path=str(test_file), bytes=11, is_file=True)
    tree = AnalyzeTree(root=str(tmp_path), total_bytes=11, nodes=[node])
    panel.set_tree_data(tree)

    # Select node in tree view
    idx = panel.tree_model.index(0, 0)
    panel.tree_view.setCurrentIndex(idx)

    selected = panel.get_selected_path()
    assert selected == str(test_file)
    assert os.path.isabs(selected)

    # 1. Test Open in Panel
    received_panel_paths = []
    panel.open_in_panel_requested.connect(lambda p: received_panel_paths.append(p))
    panel._on_open_in_panel()
    assert len(received_panel_paths) == 1
    assert received_panel_paths[0] == str(test_file)

    # 2. Test Reveal in Finder
    with patch("subprocess.Popen") as mock_popen:
        panel._on_reveal_finder()
        mock_popen.assert_called_once()
        args = mock_popen.call_args[0][0]
        assert str(test_file) in args

    # 3. Test Move to Trash with confirmation
    with patch("PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes), \
         patch("atbcmder.platform.macos.send_to_trash") as mock_trash:
        panel._on_move_to_trash()
        # Trashing runs on a DeleteWorker (issue #202); wait for it inside the patch.
        assert panel._trash_worker.wait(5000)
        qapp.processEvents()
        mock_trash.assert_called_once_with(str(test_file))

    panel.close()


def test_main_window_navigate_to_directory_vs_file(qtbot, tmp_path):
    """Verify _navigate_to_file enters directory directly and focuses file in parent."""
    from atbcmder.ui.main_window import MainWindow

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    sub_dir = tmp_path / "my_folder"
    sub_dir.mkdir()
    child_file = sub_dir / "my_file.txt"
    child_file.write_text("data")

    window = MainWindow()
    qtbot.addWidget(window)
    try:
        model = window.active_panel.current_model()
        assert model is not None

        # 1. Navigate to directory
        window._navigate_to_file(str(sub_dir))
        qtbot.waitUntil(lambda: model.current_path == str(sub_dir) and not model.is_loading, timeout=3000)
        assert model.current_path == str(sub_dir)

        # 2. Navigate to another dir
        window._navigate_to_file(str(other_dir))
        qtbot.waitUntil(lambda: model.current_path == str(other_dir) and not model.is_loading, timeout=3000)

        # 3. Navigate to file inside sub_dir
        window._navigate_to_file(str(child_file))
        qtbot.waitUntil(lambda: model.current_path == str(sub_dir) and not model.is_loading, timeout=3000)
        assert model.current_path == str(sub_dir)
        idx = model.index_of_name("my_file.txt")
        assert idx >= 0
        qtbot.waitUntil(lambda: model._active_row == idx, timeout=3000)
        assert model._active_row == idx
    finally:
        window.close()

