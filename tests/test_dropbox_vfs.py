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


def test_dropbox_path_normalization():
    """Verify that _normalize_path strips redundant slashes and maps root to empty string."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)

    assert vfs._normalize_path("/") == ""
    assert vfs._normalize_path("//") == ""
    assert vfs._normalize_path("///") == ""
    assert vfs._normalize_path("") == ""
    assert vfs._normalize_path("/folder") == "/folder"
    assert vfs._normalize_path("//folder//sub//") == "/folder/sub"
    assert vfs._normalize_path("folder/sub") == "/folder/sub"


def test_dropbox_mkdir_root_safety(mock_dropbox):
    """Verify that mkdir('/') and mkdir('') return True without calling API."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    mock_dropbox.files_create_folder_v2.reset_mock()
    assert vfs.mkdir("/") is True
    assert vfs.mkdir("") is True
    assert not mock_dropbox.files_create_folder_v2.called


def test_dropbox_mkdir_conflict_handled(mock_dropbox):
    """Verify that folder conflict/already exists error is handled gracefully as success."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    mock_dropbox.files_create_folder_v2.side_effect = Exception("path/conflict/folder")
    assert vfs.mkdir("/ExistingFolder") is True


def test_dropbox_remove_root_safety(mock_dropbox):
    """Verify that remove('/') and remove('') are rejected for safety."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    mock_dropbox.files_delete_v2.reset_mock()
    assert vfs.remove("/") is False
    assert vfs.remove("") is False
    assert not mock_dropbox.files_delete_v2.called


def test_dropbox_get_disk_usage_individual(mock_dropbox):
    """Verify get_disk_usage parses individual allocation and caches quota."""
    space_mock = MagicMock()
    space_mock.used = 2_000_000_000
    alloc_mock = MagicMock()
    alloc_mock.is_individual.return_value = True
    alloc_mock.is_team.return_value = False
    alloc_mock.get_individual.return_value.allocated = 10_000_000_000
    space_mock.allocation = alloc_mock

    mock_dropbox.users_get_space_usage.return_value = space_mock

    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    assert vfs.connect() is True

    total, used, free = vfs.get_disk_usage()
    assert total == 10_000_000_000
    assert used == 2_000_000_000
    assert free == 8_000_000_000

    # Within 30 seconds TTL, should NOT call users_get_space_usage again
    mock_dropbox.users_get_space_usage.reset_mock()
    t2, u2, f2 = vfs.get_disk_usage()
    assert (t2, u2, f2) == (total, used, free)
    assert not mock_dropbox.users_get_space_usage.called


def test_dropbox_get_disk_usage_team(mock_dropbox):
    """Verify get_disk_usage parses team allocation."""
    space_mock = MagicMock()
    space_mock.used = 50_000_000_000
    alloc_mock = MagicMock()
    alloc_mock.is_individual.return_value = False
    alloc_mock.is_team.return_value = True
    alloc_mock.get_team.return_value.allocated = 200_000_000_000
    space_mock.allocation = alloc_mock

    mock_dropbox.users_get_space_usage.return_value = space_mock

    url = VFSURL(scheme="dropbox", user="corp@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    total, used, free = vfs.get_disk_usage()
    assert total == 200_000_000_000
    assert used == 50_000_000_000
    assert free == 150_000_000_000


def test_dropbox_upload_invalidates_quota_time(mock_dropbox, tmp_path):
    """Verify that uploading or removing files invalidates quota cache timestamp."""
    test_file = tmp_path / "data.bin"
    test_file.write_bytes(b"content")

    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()
    vfs._storage_quota_time = 1234567.0

    vfs.upload(str(test_file), "/data.bin")
    assert vfs._storage_quota_time == 0.0

    vfs._storage_quota_time = 1234567.0
    vfs.remove("/data.bin")
    assert vfs._storage_quota_time == 0.0

