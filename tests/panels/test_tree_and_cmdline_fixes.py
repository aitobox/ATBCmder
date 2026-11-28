"""Regression tests: tree model on VFS URLs."""
from __future__ import annotations

from atbcmder.core.fs_model import FileEntry
from atbcmder.core.tree_model import DirTreeModel, TreeNode


def test_tree_model_fetch_children_vfs_url_does_not_raise(tmp_path):
    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
    entry = FileEntry(filepath="vfs://sftp://host/some/dir", display_name="dir")
    assert model._fetch_children(TreeNode(entry)) == []
