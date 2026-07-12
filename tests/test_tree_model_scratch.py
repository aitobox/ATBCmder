import os
import pytest
from PySide6.QtCore import QModelIndex, Qt
from atbcmder.core.tree_model import DirTreeModel, TreeNode

def test_tree_model_local_fs(tmp_path):
    d = tmp_path / "subdir"
    d.mkdir()
    f = tmp_path / "file.txt"
    f.write_text("hello")
    
    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
    # Fetch root children
    if model.canFetchMore(QModelIndex()):
        model.fetchMore(QModelIndex())
    
    assert model.rowCount(QModelIndex()) == 1  # Only 'subdir'
    
    idx = model.index(0, 0, QModelIndex())
    assert idx.isValid()
    assert model.data(idx, Qt.ItemDataRole.DisplayRole) == "subdir"
    assert model.hasChildren(idx) is True
