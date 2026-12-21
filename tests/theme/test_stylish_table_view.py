import pytest
from PySide6.QtCore import Qt, QRect
from PySide6.QtWidgets import QTableView, QApplication
from atbcmder.ui.delegates import MacFileItemDelegate
from atbcmder.core.theme_manager import ThemeManager

def test_mac_file_item_delegate(qtbot):
    ThemeManager.instance().apply("stylish")
    view = QTableView()
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    qtbot.addWidget(view)
    
    assert delegate is not None
    assert delegate.CORNER_RADIUS == 5
    assert delegate.INSET_MARGIN_X == 4
    
    ThemeManager.instance().apply("classic")


def test_mac_file_item_delegate_typography(qtbot):
    from PySide6.QtGui import QFont, QStandardItemModel
    from PySide6.QtWidgets import QStyleOptionViewItem

    model = QStandardItemModel(1, 4)
    view = QTableView()
    view.setModel(model)
    delegate = MacFileItemDelegate(view)
    qtbot.addWidget(view)

    # Column 2 (Size)
    idx_size = model.index(0, 2)
    opt_size = QStyleOptionViewItem()
    delegate.initStyleOption(opt_size, idx_size)
    assert opt_size.font.styleHint() != QFont.StyleHint.Monospace
    assert bool(opt_size.displayAlignment & Qt.AlignmentFlag.AlignRight)

    # Column 3 (Modified Date)
    idx_date = model.index(0, 3)
    opt_date = QStyleOptionViewItem()
    delegate.initStyleOption(opt_date, idx_date)
    assert opt_date.font.styleHint() != QFont.StyleHint.Monospace

    # Column 0 (Name)
    idx_name = model.index(0, 0)
    opt_name = QStyleOptionViewItem()
    delegate.initStyleOption(opt_name, idx_name)
    assert opt_name.font.styleHint() != QFont.StyleHint.Monospace


def test_file_panel_dynamic_delegate_swapping(qtbot, tmp_path):
    from atbcmder.ui.file_panel import FilePanel
    from atbcmder.ui.delegates import MacFileItemDelegate, RenameDelegate

    panel = FilePanel(str(tmp_path))
    qtbot.addWidget(panel)
    panel.add_tab(str(tmp_path))

    # Test classic theme
    ThemeManager.instance().apply("classic")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, RenameDelegate)
        assert not isinstance(delegate, MacFileItemDelegate)

    # Switch to stylish theme
    ThemeManager.instance().apply("stylish")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, MacFileItemDelegate)

    # The retired "dark" theme is stylish with a dark appearance: same delegate.
    ThemeManager.instance().apply("dark")
    for tab in panel.tabs:
        delegate = tab.table_view.itemDelegate()
        assert isinstance(delegate, MacFileItemDelegate)

    # Cleanup
    ThemeManager.instance().apply("classic")


def test_mac_file_item_delegate_selection_colors(qtbot):
    from PySide6.QtGui import QStandardItemModel, QStandardItem, QPixmap, QPainter, QColor
    from PySide6.QtWidgets import QStyleOptionViewItem, QStyle

    ThemeManager.instance().apply("stylish")
    model = QStandardItemModel(2, 4)
    item0 = QStandardItem("file1.txt")
    item1 = QStandardItem("file2.txt")
    model.setItem(0, 0, item0)
    model.setItem(1, 0, item1)

    view = QTableView()
    view.setModel(model)
    delegate = MacFileItemDelegate(view)
    view.setItemDelegate(delegate)
    qtbot.addWidget(view)
    view.show()

    # Verify paint renders without error on a pixmap
    pix = QPixmap(200, 30)
    painter = QPainter(pix)
    opt = QStyleOptionViewItem()
    opt.rect = QRect(0, 0, 200, 30)
    opt.state = QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus
    delegate.paint(painter, opt, model.index(0, 0))
    painter.end()

    ThemeManager.instance().apply("classic")


def test_get_monospace_families_no_missing_fonts():
    from atbcmder.ui.delegates import _get_monospace_families
    from PySide6.QtGui import QFontDatabase

    families = _get_monospace_families()
    assert isinstance(families, list)
    assert len(families) > 0
    # Must not contain uninstalled or non-existent fonts like "SF Mono" or generic "monospace"
    assert "SF Mono" not in families
    assert "monospace" not in families

    system_families = set(QFontDatabase.families())
    # All returned families must actually exist in the font database
    for family in families:
        assert family in system_families


def test_mac_file_item_delegate_capsule_and_metadata_hierarchy(qtbot):
    from PySide6.QtGui import QImage, QPainter, QStandardItem, QStandardItemModel
    from PySide6.QtWidgets import QStyle, QStyleOptionViewItem

    tm = ThemeManager.instance()
    tm.apply("stylish", "light")
    tokens = tm.tokens()

    model = QStandardItemModel(1, 4)
    model.setItem(0, 0, QStandardItem("Document.pdf"))
    model.setItem(0, 2, QStandardItem("1.2 MB"))
    delegate = MacFileItemDelegate()

    def paint_cell(col: int, state) -> QImage:
        img = QImage(200, 32, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.white)
        painter = QPainter(img)
        opt = QStyleOptionViewItem()
        opt.rect = QRect(0, 0, 200, 32)
        opt.state = state
        delegate.paint(painter, opt, model.index(0, col))
        painter.end()
        return img

    # Normal metadata column uses secondary text, name uses primary text.
    name_img = paint_cell(0, QStyle.StateFlag.State_None)
    size_img = paint_cell(2, QStyle.StateFlag.State_None)
    assert any(
        name_img.pixelColor(x, y).name().upper() == tokens.text
        for x in range(20, 120) for y in range(6, 26)
    )
    assert any(
        size_img.pixelColor(x, y).name().upper() == tokens.secondary
        for x in range(100, 196) for y in range(6, 26)
    )

    # Single-column selected capsule keeps outer corner pixels on tokens.surface.
    sel_img = paint_cell(0, QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_HasFocus)
    assert sel_img.pixelColor(0, 0).name().upper() == tokens.surface
    assert sel_img.pixelColor(0, 16).name().upper() == tokens.surface
    assert sel_img.pixelColor(180, 16).name().upper() == tokens.file_current

    tm.apply("classic")


