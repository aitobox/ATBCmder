import os
import pytest
from PySide6.QtCore import QModelIndex, Qt
from atbcmder.core.tree_model import DirTreeModel, TreeNode
from atbcmder.core.i18n import tr

def test_tree_model_local_fs(tmp_path):
    d = tmp_path / "subdir"
    d.mkdir()
    f = tmp_path / "file.txt"
    f.write_text("hello")
    
    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
        
    assert model.rowCount(QModelIndex()) == 1  # Only 'subdir'
    
    idx = model.index(0, 0, QModelIndex())
    assert idx.isValid()
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "subdir"
    assert model.hasChildren(idx) is True


def test_tree_model_local_fs_after_explicit_fetch_more(tmp_path):
    """The lazy ``canFetchMore``/``fetchMore`` path yields the same single-directory root."""
    (tmp_path / "subdir").mkdir()
    (tmp_path / "file.txt").write_text("hello")

    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
    if model.canFetchMore(QModelIndex()):
        model.fetchMore(QModelIndex())

    assert model.rowCount(QModelIndex()) == 1
    idx = model.index(0, 0, QModelIndex())
    assert idx.isValid()
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "subdir"
    assert model.hasChildren(idx) is True


def test_tree_model_columns(qtbot, tmp_path):
    # Setup tmp_path with a file and directory
    (tmp_path / "test.txt").write_text("hello")
    sub = tmp_path / "subfolder"
    sub.mkdir()
    
    model = DirTreeModel(str(tmp_path), show_files=True)
    
    # Check column count
    assert model.columnCount() == 4
    
    # Check headers
    assert model.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == tr("Name")
    assert model.headerData(1, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == tr("Date Modified")
    assert model.headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == tr("Size")
    assert model.headerData(3, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == tr("Type")
    
    # Row indices
    # Directories sorted before files in DirTreeModel
    idx_sub_col0 = model.index(0, 0)
    idx_sub_col3 = model.index(0, 3)
    assert model.data(idx_sub_col0, Qt.ItemDataRole.DisplayRole) == "subfolder"
    assert model.data(idx_sub_col3, Qt.ItemDataRole.DisplayRole) == tr("Folder")
    
    idx_file_col0 = model.index(1, 0)
    idx_file_col1 = model.index(1, 1)
    idx_file_col2 = model.index(1, 2)
    idx_file_col3 = model.index(1, 3)
    
    assert model.data(idx_file_col0, Qt.ItemDataRole.DisplayRole) == "test.txt"
    assert model.data(idx_file_col1, Qt.ItemDataRole.DisplayRole) != ""  # Date modified
    assert model.data(idx_file_col2, Qt.ItemDataRole.DisplayRole) == "5 B"  # Size of "hello"
    assert model.data(idx_file_col3, Qt.ItemDataRole.DisplayRole) == "txt"
    
    # Decoration role col 0
    assert model.data(idx_file_col0, Qt.ItemDataRole.DecorationRole) is not None
    # Text alignment col 2
    assert model.data(idx_file_col2, Qt.ItemDataRole.TextAlignmentRole) == (Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


def test_tree_model_sorting(qtbot, tmp_path):
    sub = tmp_path / "subfolder"
    sub.mkdir()
    (sub / "z_child.txt").write_text("child")
    (sub / "a_child.txt").write_text("child")

    z_file = tmp_path / "z_file.txt"
    a_file = tmp_path / "a_file.bin"
    z_file.write_text("hello world long")
    a_file.write_text("hi")

    # Set explicit mtime: a_file older, z_file newer
    os.utime(str(a_file), (1000, 1000))
    os.utime(str(z_file), (2000, 2000))
    
    model = DirTreeModel(str(tmp_path), show_files=True)
    
    # Fetch children of subfolder to test recursive node sorting
    sub_idx = model.index(0, 0)
    assert model.data(sub_idx) == "subfolder"
    model.fetchMore(sub_idx)
    assert model.data(model.index(0, 0, sub_idx)) == "a_child.txt"
    assert model.data(model.index(1, 0, sub_idx)) == "z_child.txt"
    
    # Directories are listed first: row 0 is subfolder, row 1 & 2 are files
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "a_file.bin"
    assert model.data(model.index(2, 0)) == "z_file.txt"
    
    # Sort descending by Name (column 0): folders stay on top!
    model.sort(0, Qt.SortOrder.DescendingOrder)
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "z_file.txt"
    assert model.data(model.index(2, 0)) == "a_file.bin"
    # Check recursive sort of subfolder children
    assert model.data(model.index(0, 0, sub_idx)) == "z_child.txt"
    assert model.data(model.index(1, 0, sub_idx)) == "a_child.txt"

    # Sort ascending by Size (column 2): subfolder (size -1), a_file.bin (2 B), z_file.txt (16 B)
    model.sort(2, Qt.SortOrder.AscendingOrder)
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "a_file.bin"
    assert model.data(model.index(2, 0)) == "z_file.txt"

    # Sort ascending by Extension (column 3): bin vs txt
    model.sort(3, Qt.SortOrder.AscendingOrder)
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "a_file.bin"
    assert model.data(model.index(2, 0)) == "z_file.txt"

    # Sort descending by Extension (column 3): folders on top, then txt vs bin
    model.sort(3, Qt.SortOrder.DescendingOrder)
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "z_file.txt"
    assert model.data(model.index(2, 0)) == "a_file.bin"

    # Sort ascending by Date Modified (column 1): a_file (mtime 1000) then z_file (mtime 2000)
    model.sort(1, Qt.SortOrder.AscendingOrder)
    assert model.data(model.index(0, 0)) == "subfolder"
    assert model.data(model.index(1, 0)) == "a_file.bin"
    assert model.data(model.index(2, 0)) == "z_file.txt"

    # Test QPersistentModelIndex row updates during sorting
    from PySide6.QtCore import QPersistentModelIndex
    p_idx = QPersistentModelIndex(model.index(1, 0))  # Currently pointing to a_file.bin at row 1
    assert p_idx.data() == "a_file.bin"

    # Sort descending by Name: a_file.bin moves to row 2
    model.sort(0, Qt.SortOrder.DescendingOrder)
    assert model.data(model.index(2, 0)) == "a_file.bin"
    assert p_idx.row() == 2
    assert p_idx.data() == "a_file.bin"





