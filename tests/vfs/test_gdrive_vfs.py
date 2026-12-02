"""
Unit tests for GDriveVFS driver with Mock Google Drive API v3.
"""

from unittest.mock import MagicMock, patch
import pytest

from atbcmder.vfs.base_network import VFSURL, RemoteEntry
from atbcmder.vfs.gdrive_vfs import GDriveVFS


@pytest.fixture
def mock_google_drive():
    with patch("atbcmder.vfs.gdrive_vfs.build") as mock_build, \
         patch("atbcmder.vfs.gdrive_vfs.Credentials") as mock_creds, \
         patch("atbcmder.vfs.gdrive_vfs.CloudAuthManager") as mock_auth_cls:

        mock_auth = MagicMock()
        mock_auth.load_tokens.return_value = "mock_valid_refresh_token"
        mock_auth_cls.return_value = mock_auth

        service = MagicMock()
        mock_build.return_value = service

        yield service


def test_gdrive_connect_and_listdir(mock_google_drive):
    """Verify that GDriveVFS connects and lists files in root folder."""
    files_mock = mock_google_drive.files.return_value
    list_mock = files_mock.list.return_value
    list_mock.execute.return_value = {
        "files": [
            {
                "id": "folder_123",
                "name": "Documents",
                "mimeType": "application/vnd.google-apps.folder",
                "modifiedTime": "2026-08-01T12:00:00Z",
            },
            {
                "id": "file_456",
                "name": "notes.txt",
                "mimeType": "text/plain",
                "size": "1024",
                "modifiedTime": "2026-08-02T12:00:00Z",
            },
            {
                "id": "gdoc_789",
                "name": "Project Proposal",
                "mimeType": "application/vnd.google-apps.document",
                "modifiedTime": "2026-08-03T12:00:00Z",
            },
        ]
    }

    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True
    assert vfs.is_connected is True

    entries = vfs.listdir("/")
    assert len(entries) == 3

    # Folder
    assert entries[0].name == "Documents"
    assert entries[0].is_dir is True

    # Plain text file
    assert entries[1].name == "notes.txt"
    assert entries[1].is_dir is False
    assert entries[1].size == 1024

    # Google Doc should have .docx appended
    assert entries[2].name == "Project Proposal.docx"
    assert entries[2].is_dir is False


def test_gdrive_duplicate_filenames(mock_google_drive):
    """Verify that multiple files with the same name are disambiguated with indexed names."""
    files_mock = mock_google_drive.files.return_value
    list_mock = files_mock.list.return_value
    list_mock.execute.return_value = {
        "files": [
            {
                "id": "file_1",
                "name": "report.pdf",
                "mimeType": "application/pdf",
                "size": "500",
                "modifiedTime": "2026-08-01T10:00:00Z",
            },
            {
                "id": "file_2",
                "name": "report.pdf",
                "mimeType": "application/pdf",
                "size": "600",
                "modifiedTime": "2026-08-01T11:00:00Z",
            },
        ]
    }

    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    vfs.connect()
    entries = vfs.listdir("/")
    assert len(entries) == 2
    assert entries[0].name == "report.pdf"
    assert entries[1].name == "report (1).pdf"


def test_gdrive_soft_delete(mock_google_drive):
    """Verify that remove() calls update(trashed=True) instead of permanent delete."""
    files_mock = mock_google_drive.files.return_value
    # Simulate resolving file ID from listdir
    list_mock = files_mock.list.return_value
    list_mock.execute.return_value = {
        "files": [
            {
                "id": "file_to_delete",
                "name": "old_data.txt",
                "mimeType": "text/plain",
                "size": "200",
            }
        ]
    }

    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    vfs.connect()
    vfs.listdir("/")

    success = vfs.remove("/old_data.txt")
    assert success is True
    files_mock.update.assert_called_with(fileId="file_to_delete", body={"trashed": True})


def test_gdrive_credentials_from_connection_manager(mock_google_drive, monkeypatch):
    """Verify that GDriveVFS resolves custom_client_id from ConnectionManager when not passed."""
    from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager

    test_conn = ConnectionConfig(
        label="My GDrive",
        scheme="gdrive",
        user="test_cm_user@gmail.com",
        custom_client_id="my-custom-cid.apps.googleusercontent.com",
        custom_client_secret="my-custom-sec",
    )
    monkeypatch.setattr(ConnectionManager, "list_connections", lambda self: [test_conn])

    url = VFSURL(scheme="gdrive", user="test_cm_user@gmail.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs._client_id == "my-custom-cid.apps.googleusercontent.com"
    assert vfs._client_secret == "my-custom-sec"


def test_session_cache_passes_cloud_credentials(mock_google_drive, monkeypatch):
    """Verify that VFSSessionCache.get_or_connect passes custom_client_id and secret."""
    from atbcmder.vfs.connection_manager import ConnectionConfig, ConnectionManager
    from atbcmder.vfs.session_cache import VFSSessionCache

    test_conn = ConnectionConfig(
        label="Cloud Connection",
        scheme="gdrive",
        user="cloud_user@gmail.com",
        custom_client_id="cm-client-id-999.apps.googleusercontent.com",
        custom_client_secret="cm-secret-888",
    )
    monkeypatch.setattr(ConnectionManager, "list_connections", lambda self: [test_conn])

    uri = "vfs://gdrive://cloud_user@gmail.com/"
    driver = VFSSessionCache.get_or_connect(uri)
    try:
        assert driver is not None
        assert driver.is_connected is True
        assert driver._client_id == "cm-client-id-999.apps.googleusercontent.com"
        assert driver._client_secret == "cm-secret-888"
    finally:
        VFSSessionCache.disconnect(uri)


def test_gdrive_invalidate_cache(mock_google_drive):
    """Verify invalidate_cache clears entries and path cache."""
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    vfs._path_cache["/MyFolder"] = "folder_1"
    vfs._path_cache["/MyFolder/file.txt"] = "file_1"
    vfs._dir_entries_cache["/MyFolder"] = [RemoteEntry(name="file.txt", path="/MyFolder/file.txt", is_dir=False)]

    # Invalidate subfolder
    vfs.invalidate_cache("/MyFolder")
    assert "/MyFolder" not in vfs._dir_entries_cache
    assert "/MyFolder/file.txt" not in vfs._path_cache

    # Invalidate root
    vfs._path_cache["/root_file.txt"] = "file_2"
    vfs.invalidate_cache("/")
    assert "/root_file.txt" not in vfs._path_cache
    assert vfs._path_cache.get("/") == "root"


def test_gdrive_refresh_does_not_wipe_panel_on_error(qtbot, mock_google_drive, monkeypatch):
    """Verify that when a refresh on Google Drive encounters an error, the panel entries are preserved."""
    from atbcmder.core.fs_model import FileSystemModel, FileEntry
    from atbcmder.vfs.session_cache import VFSSessionCache

    uri = "vfs://gdrive://test_user@gmail.com/"
    model = FileSystemModel()
    model._path = uri

    # Populate model with existing entries
    initial_entry = FileEntry.virtual(name="My Document.docx", path=f"{uri}My Document.docx", size=1024)
    model.beginResetModel()
    model._all_entries = [initial_entry]
    model._entries = [initial_entry]
    model.endResetModel()

    assert len(model.entries) == 1
    assert model.entries[0].name == "My Document.docx"

    # Now simulate a broken driver on refresh
    broken_driver = MagicMock()
    broken_driver.is_connected = True
    broken_driver.listdir.return_value = []
    broken_driver.last_error = "Connection reset by peer"
    monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda u: broken_driver)

    errors_caught = []
    model.load_error.connect(lambda msg: errors_caught.append(msg))

    # Trigger refresh
    model.refresh()
    # Wait for loader thread to finish
    if model._loader:
        qtbot.waitUntil(lambda: not model.is_loading, timeout=5000)

    # Panel entries MUST NOT be wiped empty!
    assert len(model.entries) == 1
    assert model.entries[0].name == "My Document.docx"
    assert len(errors_caught) >= 1
    assert "Connection reset by peer" in errors_caught[0]


def test_gdrive_root_double_slash_navigation(mock_google_drive):
    """Verify listdir with double/triple slashes correctly normalizes to root folder."""
    files_mock = mock_google_drive.files.return_value
    list_mock = files_mock.list.return_value
    list_mock.execute.return_value = {
        "files": [
            {
                "id": "file_root_1",
                "name": "root_item.txt",
                "mimeType": "text/plain",
                "size": "512",
                "modifiedTime": "2026-08-01T12:00:00Z",
            }
        ]
    }

    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    # Test resolving // and listdir on //
    assert vfs._normalize_path("//") == "/"
    assert vfs._normalize_path("///") == "/"
    assert vfs._resolve_id("//") == "root"

    entries = vfs.listdir("//")
    assert len(entries) == 1
    assert entries[0].name == "root_item.txt"
    assert vfs.last_error == ""


def test_gdrive_storage_quota(mock_google_drive):
    """Verify that GDriveVFS correctly fetches and parses storageQuota."""
    about_mock = mock_google_drive.about.return_value
    get_mock = about_mock.get.return_value
    get_mock.execute.return_value = {
        "user": {"emailAddress": "test@gmail.com"},
        "storageQuota": {
            "limit": "15000000000",
            "usage": "5000000000",
            "usageInDrive": "3000000000",
        }
    }

    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    total, used, free = vfs.get_disk_usage()
    assert total == 15000000000
    assert used == 5000000000
    assert free == 10000000000


def test_get_disk_usage_vfs_integration(monkeypatch):
    """Verify that file_ops.get_disk_usage queries active VFS session drivers."""
    from atbcmder.core.file_ops import get_disk_usage
    from atbcmder.vfs.session_cache import VFSSessionCache

    mock_driver = MagicMock()
    mock_driver.is_connected = True
    mock_driver.get_disk_usage.return_value = (100000000000, 20000000000, 80000000000)

    monkeypatch.setattr(VFSSessionCache, "get_session", lambda uri: mock_driver)

    total, used, free = get_disk_usage("vfs://gdrive://test@gmail.com/subfolder")
    assert total == 100000000000
    assert used == 20000000000
    assert free == 80000000000
    mock_driver.get_disk_usage.assert_called_once_with("vfs://gdrive://test@gmail.com/subfolder")


def test_fs_model_navigate_parent_avoids_double_slash(monkeypatch):
    """Verify that navigate_parent on a first-level folder navigates to root / and not //."""
    from atbcmder.core.fs_model import FileSystemModel

    model = FileSystemModel()
    model._path = "vfs://gdrive://test@gmail.com/ATBCmder"

    navigated_paths = []
    monkeypatch.setattr(model, "navigate_to", lambda p, push_history=True: navigated_paths.append(p))

    model.navigate_parent()
    assert len(navigated_paths) == 1
    assert navigated_paths[0] == "vfs://gdrive://test@gmail.com/"
    assert not navigated_paths[0].endswith("//")


def test_gdrive_mkdir_root_and_cache(mock_google_drive):
    """Verify that mkdir('/') returns True immediately, and mkdir('/newdir') caches folder id."""
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    # Root mkdir should succeed without API call
    assert vfs.mkdir("/") is True

    # Subdirectory mkdir
    create_mock = mock_google_drive.files.return_value.create.return_value
    create_mock.execute.return_value = {"id": "new_created_folder_id"}

    assert vfs.mkdir("/NewFolder") is True
    assert vfs._path_cache.get("/NewFolder") == "new_created_folder_id"


def test_gdrive_upload_populates_path_cache(mock_google_drive, tmp_path):
    """Verify that upload caches the resulting file id and invalidates quota timestamp."""
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    local_test_file = tmp_path / "test_upload.txt"
    local_test_file.write_text("Upload content")

    files_mock = mock_google_drive.files.return_value
    list_mock = files_mock.list.return_value
    list_mock.execute.return_value = {"files": []}  # No existing child

    create_mock = files_mock.create.return_value
    create_mock.next_chunk.return_value = (None, {"id": "uploaded_file_id_999"})

    assert vfs.upload(str(local_test_file), "/test_upload.txt") is True
    assert vfs._path_cache.get("/test_upload.txt") == "uploaded_file_id_999"
    assert vfs._storage_quota_time == 0.0


def test_gdrive_get_disk_usage_ttl(mock_google_drive):
    """Verify that get_disk_usage caches quota and respects TTL."""
    import time
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    about_mock = mock_google_drive.about.return_value.get.return_value
    about_mock.execute.return_value = {
        "storageQuota": {"limit": "20000000000", "usage": "10000000000"}
    }

    # Initial query
    vfs.get_disk_usage()
    assert about_mock.execute.call_count == 1

    # Second query immediately within TTL - should NOT call execute again
    vfs.get_disk_usage()
    assert about_mock.execute.call_count == 1

    # Invalidate TTL
    vfs._storage_quota_time = time.time() - 35.0
    vfs.get_disk_usage()
    assert about_mock.execute.call_count == 2






def test_gdrive_upload_fails_when_existing_file_lookup_errors(mock_google_drive, tmp_path):
    """A failed name lookup must fail the upload, not create a duplicate file."""
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    assert vfs.connect() is True

    local_test_file = tmp_path / "dup.txt"
    local_test_file.write_text("content")

    files_mock = mock_google_drive.files.return_value
    files_mock.list.return_value.execute.side_effect = RuntimeError("quota exceeded")

    with patch("atbcmder.vfs.gdrive_vfs.MediaFileUpload"):
        assert vfs.upload(str(local_test_file), "/dup.txt") is False
    assert "quota exceeded" in vfs.last_error
    files_mock.create.assert_not_called()


def test_gdrive_caches_are_bounded_lru(monkeypatch):
    """Path/meta/dir caches evict least recently used entries; root aliases stay pinned."""
    from atbcmder.vfs import gdrive_vfs

    monkeypatch.setattr(gdrive_vfs, "_PATH_CACHE_MAX", 4)
    monkeypatch.setattr(gdrive_vfs, "_META_CACHE_MAX", 2)
    monkeypatch.setattr(gdrive_vfs, "_DIR_ENTRIES_CACHE_MAX", 1)
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)

    with vfs._lock:
        for i in range(4):
            vfs._path_cache[f"/f{i}"] = f"id{i}"
            vfs._meta_cache[f"id{i}"] = {"name": f"f{i}"}
            vfs._dir_entries_cache[f"/d{i}"] = []
        vfs._trim_caches()

    assert list(vfs._path_cache) == ["/", "", "/f2", "/f3"]
    assert list(vfs._meta_cache) == ["id2", "id3"]
    assert list(vfs._dir_entries_cache) == ["/d3"]

    # A cache hit refreshes recency, so the other entry is evicted next.
    assert vfs._resolve_id("/f2") == "id2"
    with vfs._lock:
        vfs._path_cache["/f4"] = "id4"
        vfs._trim_caches()
    assert list(vfs._path_cache) == ["/", "", "/f2", "/f4"]


def test_gdrive_invalidate_cache_keeps_root_pins():
    url = VFSURL(scheme="gdrive", user="user@test.com", password="", host="", port=0, path="/")
    vfs = GDriveVFS(url)
    vfs._path_cache["/a"] = "A"
    vfs._path_cache["/a/b"] = "B"
    vfs.invalidate_cache("/a")
    assert dict(vfs._path_cache) == {"/": "root", "": "root", "/a": "A"}
    vfs.invalidate_cache()
    assert dict(vfs._path_cache) == {"/": "root", "": "root"}
