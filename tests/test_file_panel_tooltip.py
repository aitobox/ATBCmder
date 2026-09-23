import sys
import pytest
from PySide6.QtCore import Qt, QPoint, QEvent, QModelIndex
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QToolTip

from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.ui.delegates import RenameDelegate, MacFileItemDelegate, ThumbnailItemDelegate
from atbcmder.ui.file_panel import FileTableView
from atbcmder.ui.thumbnail_view import ThumbnailView


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


def test_rename_delegate_hover_tooltip_truncated_and_non_truncated(app):
    model = FileSystemModel()
    long_name = "this_is_a_very_long_file_name_that_will_definitely_be_truncated.txt"
    short_name = "short.txt"
    model._entries = [
        FileEntry.virtual("..", is_dir=True),
        FileEntry.virtual(long_name, is_dir=False),
        FileEntry.virtual(short_name, is_dir=False),
    ]

    view = FileTableView(model)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    view.setColumnWidth(0, 150)
    view.show()
    app.processEvents()

    # Find rows for long_name and short_name
    row_parent = [i for i, e in enumerate(model._entries) if e.name == ".."][0]
    row_long = [i for i, e in enumerate(model._entries) if e.name == long_name][0]
    row_short = [i for i, e in enumerate(model._entries) if e.name == short_name][0]

    # 1. Test parent dir ("..") -> should never show tooltip
    idx_parent = model.index(row_parent, 0)
    opt_parent = QStyleOptionViewItem()
    view.initViewItemOption(opt_parent)
    opt_parent.rect = view.visualRect(idx_parent)
    event = QHelpEvent(QEvent.Type.ToolTip, QPoint(10, 10), view.viewport().mapToGlobal(QPoint(10, 10)))
    ret_parent = delegate.helpEvent(event, view, opt_parent, idx_parent)
    assert ret_parent is False

    # 2. Test truncated long name -> should show tooltip with full name
    idx_long = model.index(row_long, 0)
    opt_long = QStyleOptionViewItem()
    view.initViewItemOption(opt_long)
    opt_long.rect = view.visualRect(idx_long)
    ret_long = delegate.helpEvent(event, view, opt_long, idx_long)
    assert ret_long is True
    assert QToolTip.text() == long_name

    # 3. Test non-truncated short name -> should not show tooltip
    idx_short = model.index(row_short, 0)
    opt_short = QStyleOptionViewItem()
    view.initViewItemOption(opt_short)
    opt_short.rect = view.visualRect(idx_short)
    ret_short = delegate.helpEvent(event, view, opt_short, idx_short)
    assert ret_short is False

    view.close()


def test_file_table_view_selection_tooltip(app):
    model = FileSystemModel()
    long_name = "extremely_long_file_name_for_selection_testing.markdown"
    short_name = "ok.py"
    model._entries = [
        FileEntry.virtual(long_name, is_dir=False),
        FileEntry.virtual(short_name, is_dir=False),
    ]

    view = FileTableView(model)
    view.setColumnWidth(0, 80)
    view.show()
    app.processEvents()

    idx_long = model.index(0, 0)
    idx_short = model.index(1, 0)

    # Select row long (truncated)
    view.setCurrentIndex(idx_long)
    shown = view._check_and_show_selection_tooltip(idx_long)
    assert shown is True
    assert QToolTip.text() == long_name

    # Select row short (short / not truncated at width 200)
    view.setColumnWidth(0, 200)
    view.setCurrentIndex(idx_short)
    shown_short = view._check_and_show_selection_tooltip(idx_short)
    assert shown_short is False

    # Resize column 0 to be very wide -> long name is no longer truncated
    view.setCurrentIndex(idx_long)
    view.setColumnWidth(0, 1500)
    shown_wide = view._check_and_show_selection_tooltip(idx_long)
    assert shown_wide is False

    view.close()


def test_thumbnail_view_tooltip_hover_and_selection(app):
    model = FileSystemModel()
    long_name = "an_excessively_long_filename_that_overflows_thumbnail_card_boundaries.png"
    short_name = "a.png"
    model._entries = [
        FileEntry.virtual(long_name, is_dir=False),
        FileEntry.virtual(short_name, is_dir=False),
    ]

    view = ThumbnailView(model)
    view.show()
    delegate = view.itemDelegate()

    idx_long = model.index(0, 0)
    idx_short = model.index(1, 0)

    # 1. Hover on truncated thumbnail
    opt_long = QStyleOptionViewItem()
    view.initViewItemOption(opt_long)
    opt_long.rect = view.visualRect(idx_long)
    event = QHelpEvent(QEvent.Type.ToolTip, QPoint(10, 10), view.viewport().mapToGlobal(QPoint(10, 10)))
    ret_long = delegate.helpEvent(event, view, opt_long, idx_long)
    assert ret_long is True
    assert QToolTip.text() == long_name

    # 2. Hover on non-truncated thumbnail
    opt_short = QStyleOptionViewItem()
    view.initViewItemOption(opt_short)
    opt_short.rect = view.visualRect(idx_short)
    ret_short = delegate.helpEvent(event, view, opt_short, idx_short)
    assert ret_short is False

    # 3. Selection on truncated thumbnail
    view.setCurrentIndex(idx_long)
    assert view._check_and_show_selection_tooltip(idx_long) is True
    assert QToolTip.text() == long_name

    # 4. Selection on non-truncated thumbnail
    view.setCurrentIndex(idx_short)
    assert view._check_and_show_selection_tooltip(idx_short) is False

    view.close()
