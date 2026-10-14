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


