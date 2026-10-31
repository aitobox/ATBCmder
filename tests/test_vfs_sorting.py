from unittest.mock import MagicMock, patch
from PySide6.QtCore import Qt
from atbcmder.core.fs_model import DirectoryLoader, FileSystemModel, FileEntry
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.session_cache import VFSSessionCache


def test_load_network_vfs_directory_size_and_metadata():
    mock_driver = MagicMock()
    mock_driver.listdir.return_value = [
        RemoteEntry(name="sub_dir", path="/sub_dir", is_dir=True, size=-1, mtime=100.0, mode=0o755),
        RemoteEntry(name="zero.txt", path="/zero.txt", is_dir=False, size=0, mtime=200.0, mode=0o644),
        RemoteEntry(name="none_size.txt", path="/none_size.txt", is_dir=False, size=None, mtime=250.0, mode=0o644),
        RemoteEntry(name="big.dat", path="/big.dat", is_dir=False, size=4096, mtime=300.0, mode=0o644),
    ]

    with patch("atbcmder.vfs.vfs_manager.VFSManager.get_instance") as mock_vm:
        mock_vm.return_value.get_fs.side_effect = Exception("Force fallback driver")
        with patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):
            loader = DirectoryLoader("vfs://sftp://test@host/remote", show_hidden=False)
            entries = loader._load_network_vfs()

            dir_entry = next(e for e in entries if e.name == "sub_dir")
            assert dir_entry.is_dir is True
            assert dir_entry.size == -1
            assert dir_entry.size_str == "<DIR>"
            assert dir_entry.mode == 0o755

            none_entry = next(e for e in entries if e.name == "none_size.txt")
            assert none_entry.size == 0


def test_network_vfs_sort_by_size_folders_first():
    model = FileSystemModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("zero.txt", is_dir=False, size=0, mtime=200.0),
        FileEntry.virtual("sub_dir", is_dir=True, size=-1, mtime=100.0),
        FileEntry.virtual("big.dat", is_dir=False, size=4096, mtime=300.0),
    ]
    model.sort(2, Qt.SortOrder.AscendingOrder)
    names = [e.name for e in model.entries]
    # In folders_first mode, sub_dir should be grouped with dirs (after ..) before files zero.txt and big.dat
    assert names == ["..", "sub_dir", "zero.txt", "big.dat"]


from atbcmder.core.vfs_table_model import VfsTableModel

def test_vfs_table_model_sort():
    model = VfsTableModel()
    model._entries = [
        FileEntry.virtual("..", is_dir=True, size=-1, mtime=0.0),
        FileEntry.virtual("zeta.txt", is_dir=False, size=100, mtime=1000.0),
        FileEntry.virtual("alpha.txt", is_dir=False, size=5000, mtime=500.0),
        FileEntry.virtual("folder", is_dir=True, size=-1, mtime=2000.0),
    ]

    # Sort by Name (col 0 in VfsTableModel)
    model.sort(0, Qt.SortOrder.AscendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "alpha.txt", "zeta.txt"]

    # Sort by Ext (col 1 in VfsTableModel: Name=0, Ext=1, Size=2, Date=3)
    model.sort(1, Qt.SortOrder.AscendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "alpha.txt", "zeta.txt"]

    # Sort by Size (col 2 in VfsTableModel)
    model.sort(2, Qt.SortOrder.AscendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "zeta.txt", "alpha.txt"]

    # Sort by Date (col 3 in VfsTableModel)
    model.sort(3, Qt.SortOrder.DescendingOrder)
    assert [e.name for e in model.entries] == ["..", "folder", "zeta.txt", "alpha.txt"]
