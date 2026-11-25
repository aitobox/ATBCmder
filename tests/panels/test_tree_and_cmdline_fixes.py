"""Regression tests: tree model on VFS URLs, and CommandParser quoting / relative cd."""
from __future__ import annotations

from atbcmder.core.fs_model import FileEntry
from atbcmder.core.tree_model import DirTreeModel, TreeNode
from atbcmder.ui.command_parser import CommandParser


def test_tree_model_fetch_children_vfs_url_does_not_raise(tmp_path):
    model = DirTreeModel(root_path=str(tmp_path), show_files=False)
    entry = FileEntry(filepath="vfs://sftp://host/some/dir", display_name="dir")
    assert model._fetch_children(TreeNode(entry)) == []


def test_cd_with_quoted_path_containing_spaces(tmp_path):
    target = tmp_path / "folder with spaces"
    target.mkdir()
    seen: list[str] = []
    parser = CommandParser(navigate_callback=lambda p: seen.append(p) or True)
    res = parser.parse_and_execute(f'cd "{target}"')
    assert res.success, res.message
    assert seen == [str(target)]
    res = parser.parse_and_execute(f"cd '{target}'")
    assert res.success and seen[-1] == str(target)


def test_cd_relative_resolves_against_active_panel(tmp_path):
    (tmp_path / "sub").mkdir()
    seen: list[str] = []
    parser = CommandParser(
        navigate_callback=lambda p: seen.append(p) or True,
        base_dir_provider=lambda: str(tmp_path),
    )
    assert parser.parse_and_execute("cd sub").success
    assert seen[-1] == str(tmp_path / "sub")
    assert parser.parse_and_execute("cd ..").success
    assert seen[-1] == str(tmp_path.parent)
