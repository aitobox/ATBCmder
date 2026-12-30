import sys
import pytest
from PySide6.QtCore import Qt, QPoint, QEvent, QModelIndex
from PySide6.QtGui import QHelpEvent
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QToolTip

from atbcmder.core.fs_model import FileSystemModel, FileEntry
from atbcmder.ui.delegates import RenameDelegate, MacFileItemDelegate, ThumbnailItemDelegate
from atbcmder.ui.file_panel import FileTableView
from atbcmder.ui.thumbnail_view import ThumbnailView


@pytest.mark.parametrize("name", ["filename_boundary", "临界宽度文件名"])
@pytest.mark.parametrize("font_size", [14, 28])
@pytest.mark.parametrize("show_icons", [False, True])
def test_name_tooltips_include_reserved_mark_width(qapp, qtbot, monkeypatch, name, font_size, show_icons):
    """Normal mode collapses the 22px mark gutter (keeping 4px inset); HC mode reserves 22px."""
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QStyledItemDelegate
    from atbcmder.core.config import Config
    from atbcmder.core.theme_manager import ThemeManager
    from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens

    tm = ThemeManager.instance()
    orig_theme = tm.get_theme()
    tm.apply("stylish", "light")
    try:
        Config().set("view", "show_icons", show_icons)
        model = FileSystemModel()
        model._entries = [FileEntry.virtual(name, is_dir=False)]
        view = FileTableView(model)
        view.setItemDelegate(MacFileItemDelegate(view))
        qtbot.addWidget(view)
        font = QFont(view.font())
        font.setPointSize(font_size)
        view.setFont(font)
        view.resize(1200, 240)
        view.show()
        qapp.processEvents()
        index = model.index(0, 0)
        option = QStyleOptionViewItem()
        view.initViewItemOption(option)
        ordinary_width = QStyledItemDelegate(view).sizeHint(option, index).width()
        assert bool(index.data(Qt.ItemDataRole.DecorationRole)) is show_icons
        delegate = view.itemDelegateForIndex(index)

        # Normal mode: 0px mark gutter, 4px left capsule inset -> 1-4px truncation triggers tooltip,
        # while +11px is NOT truncated.
        view.setColumnWidth(0, ordinary_width + 2)
        option.rect = view.visualRect(index)
        point = option.rect.center()
        event = QHelpEvent(QEvent.Type.ToolTip, point, view.viewport().mapToGlobal(point))
        assert delegate.helpEvent(event, view, option, index)
        assert QToolTip.text() == name
        assert view._check_and_show_selection_tooltip(index)
        assert QToolTip.text() == name

        view.setColumnWidth(0, ordinary_width + 11)
        option.rect = view.visualRect(index)
        point = option.rect.center()
        event = QHelpEvent(QEvent.Type.ToolTip, point, view.viewport().mapToGlobal(point))
        assert not delegate.helpEvent(event, view, option, index)
        assert not view._check_and_show_selection_tooltip(index)

        # High-contrast mode: reserves the 22px mark gutter, so +11px is truncated across columns.
        monkeypatch.setattr(tm, "_tokens", resolve_tokens(AppearanceState(dark=False, high_contrast=True)))
        for marked in (False, True):
            model._selected = {0} if marked else set()
            for column in (0, 1):
                hovered = model.index(0, column)
                option.rect = view.visualRect(hovered)
                point = option.rect.center()
                event = QHelpEvent(QEvent.Type.ToolTip, point, view.viewport().mapToGlobal(point))
                assert delegate.helpEvent(event, view, option, hovered)
                assert QToolTip.text() == name
            assert view._check_and_show_selection_tooltip(index)
            assert QToolTip.text() == name

        view.setColumnWidth(0, ordinary_width + 30)
        option.rect = view.visualRect(index)
        point = option.rect.center()
        event = QHelpEvent(QEvent.Type.ToolTip, point, view.viewport().mapToGlobal(point))
        assert not delegate.helpEvent(event, view, option, index)
        assert not view._check_and_show_selection_tooltip(index)
    finally:
        monkeypatch.undo()
        tm.apply(orig_theme)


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


def test_cjk_filename_truncation_detection(app):
    """Regression test: CJK filenames must correctly trigger tooltip when truncated.

    Root cause: Qt macOS style wraps CJK text to the cell width when opt.rect is set,
    returning a tiny wrapped size instead of the full text width.  The fix is to call
    sizeHint with a rect-free option so the full text width is returned.
    """
    model = FileSystemModel()
    long_cn = "这是一个非常非常长的中文文件名称用来测试截断检测是否对中日韩字符正常工作.txt"
    short_cn = "短名.txt"
    model._entries = [
        FileEntry.virtual(long_cn, is_dir=False),
        FileEntry.virtual(short_cn, is_dir=False),
    ]

    view = FileTableView(model)
    view.setColumnWidth(0, 100)  # narrow enough to truncate long Chinese name
    view.show()
    app.processEvents()

    # FileSystemModel sorts entries — look up rows by name, don't assume order
    row_long = next(i for i, e in enumerate(model._entries) if e.name == long_cn)
    row_short = next(i for i, e in enumerate(model._entries) if e.name == short_cn)
    idx_long = model.index(row_long, 0)
    idx_short = model.index(row_short, 0)

    # Long Chinese filename in narrow column must be detected as truncated
    shown_long = view._check_and_show_selection_tooltip(idx_long)
    assert shown_long is True, (
        "Long CJK filename should trigger tooltip when column is too narrow. "
        "If this fails, the CJK sizeHint wrapping bug has re-appeared."
    )
    assert QToolTip.text() == long_cn

    # Short Chinese filename in wide column must NOT trigger tooltip
    view.setColumnWidth(0, 600)
    shown_short = view._check_and_show_selection_tooltip(idx_short)
    assert shown_short is False, (
        "Short CJK filename in wide column should NOT trigger tooltip."
    )

    view.close()


def test_cjk_filename_hover_tooltip(app):
    """Regression test: CJK filenames trigger hover tooltip when column is narrow."""
    model = FileSystemModel()
    long_cn = "这是一个超级长的中文文件名用来验证悬停提示.txt"
    model._entries = [FileEntry.virtual(long_cn, is_dir=False)]

    view = FileTableView(model)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    view.setColumnWidth(0, 100)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    opt = QStyleOptionViewItem()
    view.initViewItemOption(opt)
    opt.rect = view.visualRect(idx)
    event = QHelpEvent(QEvent.Type.ToolTip, QPoint(10, 10), view.viewport().mapToGlobal(QPoint(10, 10)))

    ret = delegate.helpEvent(event, view, opt, idx)
    assert ret is True, (
        "Long CJK filename should trigger helpEvent tooltip. "
        "If this fails, the CJK sizeHint wrapping bug has re-appeared in helpEvent."
    )
    assert QToolTip.text() == long_cn

    view.close()


def test_tooltip_on_hover_row_other_columns(app):
    """Hovering on other columns (e.g. extension) on a truncated row also triggers full name tooltip."""
    model = FileSystemModel()
    long_name = "this_is_a_very_long_file_name_that_will_definitely_be_truncated.txt"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = FileTableView(model)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    view.setColumnWidth(0, 50)
    view.show()
    app.processEvents()

    # Column 1 (ext)
    idx_col1 = model.index(0, 1)
    opt = QStyleOptionViewItem()
    view.initViewItemOption(opt)
    opt.rect = view.visualRect(idx_col1)
    pos = opt.rect.center()
    event = QHelpEvent(QEvent.Type.ToolTip, pos, view.viewport().mapToGlobal(pos))

    ret = delegate.helpEvent(event, view, opt, idx_col1)
    assert ret is True
    assert QToolTip.text() == long_name

    view.close()


def test_selection_tooltip_on_mouse_release(app):
    """Clicking to select a truncated item shows tooltip on mouse release."""
    from PySide6.QtGui import QMouseEvent

    model = FileSystemModel()
    long_name = "an_extremely_long_file_name_to_test_mouse_release_tooltip.txt"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = FileTableView(model)
    view.setColumnWidth(0, 50)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    rect = view.visualRect(idx)
    pos = rect.center()

    press_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        view.viewport().mapToGlobal(pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        pos,
        view.viewport().mapToGlobal(pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )

    view.setFocus()
    view.mousePressEvent(press_ev)
    view.mouseReleaseEvent(release_ev)
    app.processEvents()

    # Process events to allow QTimer.singleShot(0, ...) to execute
    for _ in range(10):
        app.processEvents()
        if QToolTip.isVisible():
            break

    assert QToolTip.isVisible()
    assert QToolTip.text() == long_name

    view.close()


def test_tooltip_hidden_on_rename_editor(app):
    """Entering rename edit mode hides any active tooltip."""
    from PySide6.QtWidgets import QStyleOptionViewItem

    model = FileSystemModel()
    long_name = "filename_to_rename_without_tooltip_obscuring.txt"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = FileTableView(model)
    view.setColumnWidth(0, 50)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    view.setCurrentIndex(idx)
    view._check_and_show_selection_tooltip(idx)
    assert QToolTip.isVisible()

    # Enter edit mode
    view.edit(idx)
    assert not QToolTip.isVisible()

    view.close()


def test_tooltip_restored_on_focus_in(app):
    """Switching panel focus back to table view restores tooltip for truncated item."""
    from PySide6.QtGui import QFocusEvent

    model = FileSystemModel()
    long_name = "filename_to_restore_tooltip_on_focus_in.txt"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = FileTableView(model)
    view.setColumnWidth(0, 50)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    view.setCurrentIndex(idx)

    # Focus out hides tooltip
    focus_out = QFocusEvent(QEvent.Type.FocusOut)
    view.focusOutEvent(focus_out)
    assert not QToolTip.isVisible()

    # Focus in restores tooltip
    focus_in = QFocusEvent(QEvent.Type.FocusIn)
    view.focusInEvent(focus_in)
    assert QToolTip.isVisible()
    assert QToolTip.text() == long_name

    view.close()


def test_tooltip_hidden_on_double_click(app):
    """Double clicking an entry dismisses tooltip."""
    model = FileSystemModel()
    long_name = "filename_to_double_click_test.txt"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = FileTableView(model)
    view.setColumnWidth(0, 50)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    view.setCurrentIndex(idx)
    view._check_and_show_selection_tooltip(idx)
    assert QToolTip.isVisible()

    view._on_double_clicked(idx)
    app.processEvents()
    assert not QToolTip.isVisible()

    view.close()


def test_thumbnail_view_selection_tooltip_on_mouse_release(app):
    """Clicking to select a truncated card in ThumbnailView shows tooltip on mouse release."""
    from PySide6.QtGui import QMouseEvent

    model = FileSystemModel()
    long_name = "an_excessively_long_filename_that_overflows_thumbnail_card_boundaries.png"
    model._entries = [FileEntry.virtual(long_name, is_dir=False)]

    view = ThumbnailView(model)
    view.show()
    app.processEvents()

    idx = model.index(0, 0)
    rect = view.visualRect(idx)
    pos = rect.center()

    press_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        view.viewport().mapToGlobal(pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release_ev = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        pos,
        view.viewport().mapToGlobal(pos),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )

    view.setFocus()
    view.mousePressEvent(press_ev)
    view.mouseReleaseEvent(release_ev)
    app.processEvents()

    for _ in range(10):
        app.processEvents()
        if QToolTip.isVisible():
            break

    assert QToolTip.isVisible()
    assert QToolTip.text() == long_name

    view.close()

