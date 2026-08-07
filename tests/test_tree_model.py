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
    assert model.data(idx_file_col3, Qt.ItemDataRole.DisplayRole) == ".txt"
    
    # Decoration role col 0
    assert model.data(idx_file_col0, Qt.ItemDataRole.DecorationRole) is not None
    # Text alignment col 2
    assert model.data(idx_file_col2, Qt.ItemDataRole.TextAlignmentRole) == (Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)


