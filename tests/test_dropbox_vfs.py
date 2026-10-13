"""
Unit tests for DropboxVFS driver with Mock Dropbox API v2.
"""

from unittest.mock import MagicMock, patch
import pytest

from atbcmder.vfs.base_network import VFSURL, RemoteEntry
from atbcmder.vfs.dropbox_vfs import DropboxVFS


@pytest.fixture
def mock_dropbox():
    with patch("atbcmder.vfs.dropbox_vfs.dropbox.Dropbox") as mock_dbx_cls, \
         patch("atbcmder.vfs.dropbox_vfs.CloudAuthManager") as mock_auth_cls:

        mock_auth = MagicMock()
        mock_auth.load_tokens.return_value = "mock_dbx_refresh_token"
        mock_auth_cls.return_value = mock_auth

        client = MagicMock()
        mock_dbx_cls.return_value = client

        yield client


def test_dropbox_listdir_pagination(mock_dropbox):
    """Verify listdir handles cursor pagination across multiple pages."""
    # Page 1
    page1 = MagicMock()
    page1.has_more = True
    page1.cursor = "cursor_page_2"

    entry1 = MagicMock()
    entry1.name = "Documents"
    entry1.path_display = "/Documents"
    # Is folder
    type(entry1).__name__ = "FolderMetadata"
    mock_folder_meta = MagicMock()
    mock_folder_meta.name = "Documents"
    mock_folder_meta.path_display = "/Documents"

    page1.entries = [mock_folder_meta]

    # Page 2
    page2 = MagicMock()
    page2.has_more = False
    mock_file_meta = MagicMock()
    mock_file_meta.name = "data.csv"
    mock_file_meta.path_display = "/data.csv"
    mock_file_meta.size = 2048
    mock_file_meta.client_modified = MagicMock()
    mock_file_meta.client_modified.timestamp.return_value = 1700000000.0

    page2.entries = [mock_file_meta]

    # Wire up folder metadata class checks
    with patch("atbcmder.vfs.dropbox_vfs.FolderMetadata", type(mock_folder_meta)), \
         patch("atbcmder.vfs.dropbox_vfs.FileMetadata", type(mock_file_meta)):

        mock_dropbox.files_list_folder.return_value = page1
        mock_dropbox.files_list_folder_continue.return_value = page2

        url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
        vfs = DropboxVFS(url)
        assert vfs.connect() is True

        entries = vfs.listdir("/")
        assert len(entries) == 2
        assert entries[0].name == "Documents"
        assert entries[0].is_dir is True
        assert entries[1].name == "data.csv"
        assert entries[1].is_dir is False
        assert entries[1].size == 2048


def test_dropbox_upload_small_file(mock_dropbox, tmp_path):
    """Verify that files <= 150MB use direct files_upload."""
    test_file = tmp_path / "small.txt"
    test_file.write_text("hello dropbox")

    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    success = vfs.upload(str(test_file), "/small.txt")
    assert success is True
    assert mock_dropbox.files_upload.called


def test_dropbox_mkdir_and_delete(mock_dropbox):
    """Verify that mkdir and remove call files_create_folder_v2 and files_delete_v2."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    assert vfs.mkdir("/NewFolder") is True
    mock_dropbox.files_create_folder_v2.assert_called_with("/NewFolder")

    assert vfs.remove("/file.txt") is True
    mock_dropbox.files_delete_v2.assert_called_with("/file.txt")
