from unittest.mock import MagicMock, patch
import pytest

from atbcmder.core.fs_model import DirectoryLoader
from atbcmder.vfs.base_network import RemoteEntry
from atbcmder.vfs.session_cache import VFSSessionCache


def test_load_network_vfs_hidden_filtering():
    mock_driver = MagicMock()
    mock_driver.listdir.return_value = [
        RemoteEntry(name="visible.txt", path="/visible.txt", is_dir=False, size=10, mtime=0.0),
        RemoteEntry(name=".hidden", path="/.hidden", is_dir=False, size=10, mtime=0.0),
    ]

    with patch.object(VFSSessionCache, "get_or_connect", return_value=mock_driver):
        loader = DirectoryLoader("vfs://sftp://test@host/", show_hidden=False)
        entries = loader._load_network_vfs()

        # Since show_hidden=False, we should only see visible.txt
        assert len(entries) == 1
        assert entries[0].name == "visible.txt"

        # Now test with show_hidden=True
        loader_hidden = DirectoryLoader("vfs://sftp://test@host/", show_hidden=True)
        entries_hidden = loader_hidden._load_network_vfs()

        assert len(entries_hidden) == 2
