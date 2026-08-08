import pytest
from unittest.mock import patch
from PySide6.QtCore import Qt, QPoint, QModelIndex
from PySide6.QtWidgets import QMenu, QWidget
from atbcmder.ui.tree_view import DirTreeView
from atbcmder.core.i18n import tr

def test_tree_view_init(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    assert view.model() is not None
    assert not view.tree_model.show_files

def test_tree_view_toggle_show_files(qtbot, tmp_path, monkeypatch):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    old_model = view.tree_model
    assert not old_model.show_files
    
    with patch.object(QMenu, "exec", return_value=None):
        view._show_context_menu(QPoint(10, 10))
    
    menus = view.findChildren(QMenu)
    assert len(menus) == 1
    action = menus[0].actions()[0]
    
    action.trigger()
    
    assert view.tree_model is not old_model
    assert view.tree_model.show_files
    assert view.model() is view.tree_model

def test_tree_view_show_context_menu(qtbot, tmp_path, monkeypatch):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    with patch.object(QMenu, "exec", return_value=None):
        view._show_context_menu(QPoint(10, 10))
    
    menus = view.findChildren(QMenu)
    assert len(menus) == 1
    menu = menus[0]
    
    actions = menu.actions()
    assert len(actions) == 1
    assert actions[0].text() in ("Show Files", tr("Show Files"))
    assert actions[0].isCheckable()
    assert actions[0].parent() is menu
    menu.close()

def test_tree_view_on_clicked(qtbot, tmp_path):
    test_dir = tmp_path / "dummy_dir"
    test_dir.mkdir()
    
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    qtbot.waitUntil(lambda: view.model().rowCount(QModelIndex()) > 0, timeout=2000)
    
    index = view.model().index(0, 0)
    assert index.isValid()
    
    with qtbot.waitSignal(view.path_selected, timeout=1000) as blocker:
        view.clicked.emit(index)
        
    assert blocker.signal_triggered
    node = index.internalPointer()
    assert blocker.args[0] == node.entry.path

def test_tree_view_on_clicked_invalid_index(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)
    
    invalid_index = QModelIndex()
    assert not invalid_index.isValid()
    
    with qtbot.assertNotEmitted(view.path_selected):
        view._on_clicked(invalid_index)

def test_tree_view_ui_configuration(qtbot, tmp_path):
    from PySide6.QtWidgets import QAbstractItemView, QHeaderView
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)

    assert view.isSortingEnabled()
    assert view.selectionBehavior() == QAbstractItemView.SelectionBehavior.SelectRows
    assert view.uniformRowHeights()
    assert not view.isHeaderHidden()
    assert view.header().sectionsClickable()
    assert not view.header().stretchLastSection()
    assert view.header().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch

def test_tree_view_column_widths(qtbot, tmp_path):
    view = DirTreeView(root_path=str(tmp_path))
    qtbot.addWidget(view)

    view.setColumnHidden(1, False)
    view.setColumnHidden(2, False)
    view.setColumnHidden(3, False)
    
    assert view.columnWidth(1) == 150
    assert view.columnWidth(2) == 100
    assert view.columnWidth(3) == 100

