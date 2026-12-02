"""
Unit tests for DropboxVFS driver with Mock Dropbox API v2.
"""

from unittest.mock import MagicMock, patch
import pytest

from atbcmder.vfs.base_network import VFSURL, RemoteEntry
from atbcmder.vfs.dropbox_vfs import DropboxVFS


def test_missing_sdk_gives_localized_installation_guidance(monkeypatch: pytest.MonkeyPatch) -> None:
    """An installed app cannot repair itself with pip or start authorization."""
    import atbcmder.vfs.dropbox_vfs as module

    url = VFSURL(scheme="dropbox", user="test", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    monkeypatch.setattr(module, "HAS_DROPBOX", False)
    translated = "此安装版本无法使用 Dropbox。请更新或重新安装 ATBCmder。"
    message = "Dropbox support is unavailable in this installation. Please update or reinstall ATBCmder."
    with patch.object(module, "tr", side_effect=lambda text: translated if text == message else text), \
         patch.object(module, "CloudAuthManager") as auth:
        assert vfs.connect() is False
    assert vfs.last_error == translated
    assert "pip install" not in vfs.last_error
    auth.assert_not_called()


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
    """Verify that files <= 8 MiB use direct files_upload."""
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


def test_dropbox_invalidate_cache(mock_dropbox):
    """Verify that invalidate_cache resets storage quota and timestamp."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    vfs._storage_quota = (1000, 500, 500)
    vfs._storage_quota_time = 99999.0

    vfs.invalidate_cache()
    assert vfs._storage_quota == (0, 0, 0)
    assert vfs._storage_quota_time == 0.0


def test_dropbox_stat_not_found_does_not_pollute_last_error(mock_dropbox):
    """Verify stat returns None on not_found without polluting last_error."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    mock_dropbox.files_get_metadata.side_effect = Exception("path/not_found/...")
    st = vfs.stat("/missing_file.txt")
    assert st is None
    assert vfs.last_error == ""


def test_dropbox_makedirs_recursive(mock_dropbox):
    """Verify makedirs creates parent directories in sequence."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    # Neither exists initially
    mock_dropbox.files_get_metadata.side_effect = Exception("path/not_found/...")

    created_paths = []
    def fake_create(p):
        created_paths.append(p)
        return MagicMock()
    mock_dropbox.files_create_folder_v2.side_effect = fake_create

    ok = vfs.makedirs("/A/B/C")
    assert ok is True
    assert created_paths == ["/A", "/A/B", "/A/B/C"]


def test_dropbox_download_chunked_streaming(mock_dropbox, tmp_path):
    """Verify download streams chunks with progress callback."""
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    mock_meta = MagicMock()
    mock_meta.size = 20
    mock_resp = MagicMock()
    mock_resp.iter_content.return_value = [b"1234567890", b"0987654321"]
    mock_dropbox.files_download.return_value = (mock_meta, mock_resp)

    dest_file = tmp_path / "downloaded.dat"
    progress_calls = []

    def on_progress(done, total):
        progress_calls.append((done, total))

    ok = vfs.download("/test.dat", str(dest_file), progress_callback=on_progress)
    assert ok is True
    assert dest_file.read_bytes() == b"12345678900987654321"
    assert progress_calls == [(10, 20), (20, 20)]
    assert mock_resp.close.called


def test_dropbox_listdir_opportunistic_quota_refresh(mock_dropbox):
    """Verify listdir refreshes quota if cached quota is older than 120s."""
    import time
    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()

    page = MagicMock()
    page.has_more = False
    page.entries = []
    mock_dropbox.files_list_folder.return_value = page

    space_mock = MagicMock()
    space_mock.used = 100
    alloc_mock = MagicMock()
    alloc_mock.is_individual.return_value = True
    alloc_mock.is_team.return_value = False
    alloc_mock.get_individual.return_value.allocated = 1000
    space_mock.allocation = alloc_mock
    mock_dropbox.users_get_space_usage.return_value = space_mock

    # Set quota time to ancient
    vfs._storage_quota_time = time.time() - 200
    mock_dropbox.users_get_space_usage.reset_mock()

    entries = vfs.listdir("/")
    assert entries == []
    assert mock_dropbox.users_get_space_usage.called
    assert vfs._storage_quota == (1000, 100, 900)




def test_dropbox_upload_above_8mib_uses_session(mock_dropbox, tmp_path):
    """Files above 8 MiB stream through the upload session instead of one f.read()."""
    from atbcmder.vfs import dropbox_vfs

    assert dropbox_vfs.LARGE_FILE_THRESHOLD == dropbox_vfs.CHUNK_SIZE == 8 * 1024 * 1024
    size = dropbox_vfs.CHUNK_SIZE * 2 + 123
    test_file = tmp_path / "big.bin"
    test_file.write_bytes(b"\0" * size)
    mock_dropbox.files_upload_session_start.return_value = MagicMock(session_id="sid")

    url = VFSURL(scheme="dropbox", user="me@corp.com", password="", host="", port=0, path="/")
    vfs = DropboxVFS(url)
    vfs.connect()
    progress: list[tuple[int, int]] = []
    assert vfs.upload(str(test_file), "/big.bin", progress_callback=lambda d, t: progress.append((d, t)))

    assert not mock_dropbox.files_upload.called
    assert mock_dropbox.files_upload_session_start.called
    assert mock_dropbox.files_upload_session_append_v2.call_count == 1
    assert mock_dropbox.files_upload_session_finish.called
    assert progress[-1] == (size, size)
    assert [d for d, _ in progress] == sorted(d for d, _ in progress)
