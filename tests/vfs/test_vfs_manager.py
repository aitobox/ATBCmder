"""
Unit tests for VFSManager.
"""

import sys
import zipfile
from unittest.mock import patch, MagicMock

import fsspec
import pytest
from fsspec.implementations.local import LocalFileSystem
from atbcmder.vfs.session_cache import VFSSessionCache
from atbcmder.vfs.vfs_manager import VFSManager
from tests.vfs._helpers import ContentVFS


@pytest.fixture(autouse=True)
def reset_vfs_manager():
    VFSManager.reset_instance()
    yield
    VFSManager.reset_instance()


def test_vfs_manager_singleton():
    mgr1 = VFSManager.get_instance()
    mgr2 = VFSManager.get_instance()
    assert mgr1 is mgr2


def test_local_path_parsing():
    mgr = VFSManager.get_instance()
    fs, clean_path = mgr.get_fs("/tmp/test_dir")
    assert isinstance(fs, LocalFileSystem)
    assert clean_path == "/tmp/test_dir"


def test_file_url_parsing():
    mgr = VFSManager.get_instance()
    fs, clean_path = mgr.get_fs("file:///tmp/test_dir")
    assert isinstance(fs, LocalFileSystem)
    assert clean_path == "/tmp/test_dir"


def test_vfs_sftp_url_parsing():
    mgr = VFSManager.get_instance()
    url = "vfs://sftp://user@example.com:22/home/user/docs"

    parsed = mgr.parse_url(url)
    assert parsed["scheme"] == "sftp"
    assert parsed["user"] == "user"
    assert parsed["host"] == "example.com"
    assert parsed["port"] == 22
    assert parsed["clean_path"] == "/home/user/docs"
    assert parsed["cache_key"] == "sftp://user@example.com:22"

    mock_fs = MagicMock()
    # SFTP uses the host-key-verifying subclass, not fsspec.filesystem (#117).
    with patch("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", return_value=mock_fs) as mock_fsspec:
        fs1, clean_path1 = mgr.get_fs(url)
        assert fs1 is mock_fs
        assert clean_path1 == "/home/user/docs"
        mock_fsspec.assert_called_once_with("example.com", port=22, username="user")

        # Second call should return cached fs instance without re-instantiating fsspec.filesystem
        fs2, clean_path2 = mgr.get_fs(url)
        assert fs2 is fs1
        assert clean_path2 == "/home/user/docs"
        assert mock_fsspec.call_count == 1


def test_vfs_smb_and_webdav_url_parsing():
    mgr = VFSManager.get_instance()
    
    smb_url = "vfs://smb://admin:secret@nas.local:445/share/files"
    parsed_smb = mgr.parse_url(smb_url)
    assert parsed_smb["scheme"] == "smb"
    assert parsed_smb["user"] == "admin"
    assert parsed_smb["password"] == "secret"
    assert parsed_smb["host"] == "nas.local"
    assert parsed_smb["port"] == 445
    assert parsed_smb["clean_path"] == "/share/files"
    assert parsed_smb["cache_key"] == "smb://admin@nas.local:445"

    webdav_url = "vfs://webdav://admin@192.168.100.112:5244/dav/kuake/Videos/"
    parsed_dav = mgr.parse_url(webdav_url)
    assert parsed_dav["scheme"] == "webdav"
    assert parsed_dav["user"] == "admin"
    assert parsed_dav["host"] == "192.168.100.112"
    assert parsed_dav["port"] == 5244
    assert parsed_dav["clean_path"] == "/dav/kuake/Videos/"
    assert parsed_dav["cache_key"] == "webdav://admin@192.168.100.112:5244"
    assert parsed_dav["fs_kwargs"]["host"] == "192.168.100.112"
    assert parsed_dav["fs_kwargs"]["port"] == 5244
    assert parsed_dav["fs_kwargs"]["secure"] is False


def _fake_webdav3(listing: list[dict]) -> MagicMock:
    """A stand-in for the webdav3.client module whose Client lists *listing*."""
    client = MagicMock()
    client.list.return_value = listing
    return MagicMock(Client=MagicMock(return_value=client))


def _without_webdav4(fake_webdav3: MagicMock) -> dict:
    """sys.modules overrides matching the packaged app: webdavclient3 only."""
    return {"webdav4": None, "webdav4.fsspec": None, "webdav3": fake_webdav3, "webdav3.client": fake_webdav3}


def test_webdav_get_fs_lists_without_webdav4():
    mgr = VFSManager.get_instance()
    fake = _fake_webdav3([
        {"path": "/dav/Videos/", "isdir": True, "name": "Videos"},
        {"path": "/dav/Videos/a.mp4", "isdir": False, "name": "a.mp4", "size": "5"},
    ])
    with patch.dict(sys.modules, _without_webdav4(fake)):
        fs, clean_path = mgr.get_fs("vfs://webdav://admin@192.168.100.112:5244/dav/Videos/")
        names = fs.ls(clean_path, detail=False)

    assert clean_path == "/dav/Videos/"
    assert names == ["/dav/Videos/a.mp4"]
    options = fake.Client.call_args.args[0]
    assert options["webdav_hostname"] == "http://192.168.100.112:5244"
    assert options["webdav_login"] == "admin"


def test_webdav_archive_target_opens_without_webdav4():
    # 7z/RAR archives on a WebDAV server build their target this way.
    mgr = VFSManager.get_instance()
    parsed = mgr.parse_url("vfs://webdavs://admin@nas.example:8443/files")
    fake = _fake_webdav3([])
    with patch.dict(sys.modules, _without_webdav4(fake)):
        target = fsspec.filesystem(parsed["scheme"], skip_instance_cache=True, **parsed["fs_kwargs"])
        assert target.ls("/files", detail=False) == []

    assert fake.Client.call_args.args[0]["webdav_hostname"] == "https://nas.example:8443"


def test_webdav_get_fs_propagates_verify_ssl_false():
    mgr = VFSManager.get_instance()
    fake = _fake_webdav3([])
    with (
        patch(
            "atbcmder.vfs.vfs_manager._resolve_connection_options",
            return_value={"verify_ssl": False, "timeout": 15},
        ),
        patch.dict(sys.modules, _without_webdav4(fake)),
    ):
        fs, _clean_path = mgr.get_fs("vfs://webdavs://admin@nas.local:8443/files")

    assert fs.driver._verify_ssl is False
    assert fake.Client.return_value.verify is False


def test_webdav_get_fs_uses_remote_path_from_saved_connection():
    """AList/OpenList mount WebDAV under a subpath (e.g. /dav); root / returns 405."""
    mgr = VFSManager.get_instance()
    fake = _fake_webdav3([])
    with (
        patch(
            "atbcmder.vfs.vfs_manager._resolve_connection_options",
            return_value={"verify_ssl": True, "timeout": 15, "remote_path": "/dav"},
        ),
        patch.dict(sys.modules, _without_webdav4(fake)),
    ):
        fs, clean_path = mgr.get_fs("vfs://webdav://admin@192.168.100.112:5244/dav/tianyi10T/tabby.zip")

    assert clean_path == "/dav/tianyi10T/tabby.zip"
    assert fs.driver._remote_root == "/dav"
    options = fake.Client.call_args.args[0]
    assert options["webdav_hostname"] == "http://192.168.100.112:5244"
    assert options["webdav_root"] == "/dav"


def test_webdav_get_fs_uses_remote_root_from_active_session():
    """Ad-hoc WebDAV sessions without a saved connection still pass their _remote_root."""
    from atbcmder.vfs.session_cache import VFSSessionCache

    mgr = VFSManager.get_instance()
    fake = _fake_webdav3([])
    active_driver = MagicMock()
    active_driver._remote_root = "/dav"
    with (
        patch.object(
            VFSSessionCache,
            "iter_session_items",
            return_value=[("webdav://admin@192.168.100.112:5244", active_driver)],
        ),
        patch("atbcmder.vfs.vfs_manager._resolve_connection_options", return_value={}),
        patch.dict(sys.modules, _without_webdav4(fake)),
    ):
        fs, clean_path = mgr.get_fs("vfs://webdav://admin@192.168.100.112:5244/dav/backup/tabby.zip")

    assert clean_path == "/dav/backup/tabby.zip"
    assert fs.driver._remote_root == "/dav"
    assert fake.Client.call_args.args[0]["webdav_root"] == "/dav"


def test_webdav_get_fs_does_not_force_saved_root_for_unrelated_path():
    mgr = VFSManager.get_instance()
    fake = _fake_webdav3([])
    with (
        patch(
            "atbcmder.vfs.vfs_manager._resolve_connection_options",
            return_value={"verify_ssl": True, "timeout": 15, "remote_path": "/dav"},
        ),
        patch.dict(sys.modules, _without_webdav4(fake)),
    ):
        fs, _clean_path = mgr.get_fs("vfs://webdav://admin@192.168.100.112:5244/other/file.txt")

    assert fs.driver._remote_root == ""
    assert "webdav_root" not in fake.Client.call_args.args[0]


@pytest.fixture
def webdav_clients():
    """Fake webdav3 clients, one per connection opened, each serving a small ZIP file."""
    clients: list[MagicMock] = []

    def connect(options: dict) -> MagicMock:
        client = MagicMock(options=options)
        client.info.return_value = {"path": "/a.zip", "isdir": False, "name": "a.zip", "size": "1"}
        client.list.return_value = [client.info.return_value]

        def download(_remote: str, local: str) -> None:
            with zipfile.ZipFile(local, "w") as archive:
                archive.writestr("hello.txt", "hello")

        client.download_sync.side_effect = download
        clients.append(client)
        return client

    with patch.dict(sys.modules, _without_webdav4(MagicMock(Client=connect))):
        yield clients


# The same server over HTTP and over HTTPS.
webdav_pairs = pytest.mark.parametrize(("http_url", "https_url"), [
    ("vfs://webdav://admin@nas.example:80", "vfs://webdavs://admin@nas.example:443"),
    ("vfs://webdav://admin@nas.example", "vfs://webdavs://admin@nas.example"),
    ("vfs://webdav://nas.example", "vfs://webdavs://nas.example"),
    ("vfs://webdav://admin@nas.example:8443", "vfs://webdavs://admin@nas.example:8443"),
], ids=["ports", "default-ports", "no-user", "same-port"])


@webdav_pairs
@pytest.mark.parametrize("https_first", [False, True], ids=["http-first", "https-first"])
def test_webdav_http_and_https_never_share_a_connection(webdav_clients, http_url, https_url, https_first):
    """Regression: a webdavs:// address reused the open plain HTTP connection, and the other way round."""
    mgr = VFSManager.get_instance()
    urls = [https_url, http_url] if https_first else [http_url, https_url]
    opened = [mgr.get_fs(f"{url}/")[0] for url in urls]

    schemes = [client.options["webdav_hostname"].split("://")[0] for client in webdav_clients]
    assert schemes == (["https", "http"] if https_first else ["http", "https"])
    assert [mgr.get_fs(f"{url}/other")[0] for url in urls] == opened  # each is still reused
    assert len(webdav_clients) == 2


def test_webdav_default_port_reuses_the_connection(webdav_clients):
    mgr = VFSManager.get_instance()
    for scheme, port in (("webdav", 80), ("webdavs", 443)):
        with_port, _ = mgr.get_fs(f"vfs://{scheme}://admin@nas.example:{port}/")
        assert mgr.get_fs(f"vfs://{scheme}://admin@nas.example/")[0] is with_port


def test_webdav_on_port_443_does_not_lend_its_ssl_option_to_webdavs(webdav_clients):
    """Both use HTTPS there, but each scheme has its own saved connection and SSL box."""
    mgr = VFSManager.get_instance()
    with patch(
        "atbcmder.vfs.vfs_manager._resolve_connection_options",
        side_effect=lambda scheme, *_: {"verify_ssl": scheme == "webdavs"},
    ):
        unchecked, _ = mgr.get_fs("vfs://webdav://admin@nas.example:443/")
        checked, _ = mgr.get_fs("vfs://webdavs://admin@nas.example:443/")

    assert unchecked.driver._verify_ssl is False
    assert checked.driver._verify_ssl is True


@webdav_pairs
def test_webdav_remove_from_cache_closes_only_the_named_connection(webdav_clients, http_url, https_url):
    mgr = VFSManager.get_instance()
    http_fs, _ = mgr.get_fs(f"{http_url}/")
    https_fs, _ = mgr.get_fs(f"{https_url}/")

    mgr.remove_from_cache(f"{http_url}/")
    assert not http_fs.driver.is_connected
    assert https_fs.driver.is_connected
    assert mgr.get_fs(f"{https_url}/")[0] is https_fs

    mgr.remove_from_cache(f"{https_url}/")
    assert not https_fs.driver.is_connected


@webdav_pairs
def test_webdav_close_archives_closes_only_those_on_the_named_server(webdav_clients, http_url, https_url):
    mgr = VFSManager.get_instance()
    http_zip, _ = mgr.get_fs(f"vfs://zip://::{http_url.removeprefix('vfs://')}/a.zip")
    https_zip, _ = mgr.get_fs(f"vfs://zip://::{https_url.removeprefix('vfs://')}/a.zip")
    assert http_zip is not https_zip

    mgr.close_archives_backed_by(f"{http_url}/a.zip")
    with pytest.raises(ValueError, match="closed"):
        http_zip.cat_file("hello.txt")
    assert https_zip.cat_file("hello.txt") == b"hello"

    mgr.close_archives_backed_by(f"{https_url}/")  # a folder closes the archives in it
    with pytest.raises(ValueError, match="closed"):
        https_zip.cat_file("hello.txt")


@pytest.mark.parametrize("drop", [
    VFSSessionCache.disconnect,
    lambda uri: VFSManager.get_instance().remove_from_cache(uri),
], ids=["disconnect", "remove_from_cache"])
def test_webdav_reopens_after_its_connection_was_closed(webdav_clients, drop):
    """Regression: fsspec handed back the closed connection, which listed an empty folder."""
    mgr = VFSManager.get_instance()
    uri = "vfs://webdav://admin@nas.example/"
    closed, _ = mgr.get_fs(uri)
    drop(uri)

    fs, path = mgr.get_fs(uri)
    assert fs is not closed
    assert fs.ls(path, detail=False) == ["/a.zip"]
    assert len(webdav_clients) == 2


@pytest.mark.parametrize("archive_first", [False, True])
def test_webdav_archive_outlives_the_panel_connection(webdav_clients, archive_first):
    mgr = VFSManager.get_instance()
    uri = "vfs://webdav://admin@nas.example/"
    archive_uri = "vfs://zip://::webdav://admin@nas.example/a.zip"
    for opened in [archive_uri, uri] if archive_first else [uri, archive_uri]:
        mgr.get_fs(opened)

    mgr.remove_from_cache(uri)
    assert mgr.get_fs(archive_uri)[0].cat_file("hello.txt") == b"hello"


@pytest.fixture
def cloud_accounts(monkeypatch):
    """Fake cloud drives holding one file each, named after the account and the connection."""
    connected: list[str] = []

    def create_driver(url, **_options):
        connected.append(url.user)
        driver = ContentVFS()
        driver._url = url
        driver.put(f"/{url.user} {connected.count(url.user)}", b"")
        return driver

    monkeypatch.setattr("atbcmder.vfs.session_cache.create_driver", create_driver)
    VFSSessionCache.close_all()
    yield
    VFSSessionCache.close_all()


@pytest.mark.parametrize("scheme", ["gdrive", "dropbox"])
def test_cloud_accounts_are_never_mixed_up(cloud_accounts, scheme):
    """Regression: the second account opened on a thread got the files of the first."""
    mgr = VFSManager.get_instance()
    for account in ("alice@example.com", "bob@example.com", "alice@example.com"):
        fs, path = mgr.get_fs(f"vfs://{scheme}://{account}/")
        assert fs.ls(path, detail=False) == [f"/{account} 1"]


@pytest.mark.parametrize("scheme", ["gdrive", "dropbox"])
def test_cloud_drive_reopens_after_disconnecting(cloud_accounts, scheme):
    mgr = VFSManager.get_instance()
    uri = f"vfs://{scheme}://alice@example.com/"
    mgr.get_fs(uri)
    VFSSessionCache.disconnect(uri)
    fs, path = mgr.get_fs(uri)
    assert fs.ls(path, detail=False) == ["/alice@example.com 2"]


def test_smb_chained_archive_opens_via_samba_mounter_without_smbprotocol(tmp_path):
    from atbcmder.vfs.base_network import parse_vfs_url
    from atbcmder.vfs.samba_mounter import SambaMounter
    from atbcmder.vfs.session_cache import VFSSessionCache

    mount_dir = tmp_path / "smb_mount"
    archive_file = mount_dir / "sub" / "pack.zip"
    archive_file.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive_file, "w") as zf:
        zf.writestr("hello.txt", b"hi smb")

    smb_uri = "vfs://smb://user@nas.local:445/share/sub/pack.zip"
    driver = SambaMounter(parse_vfs_url(smb_uri))
    driver.local_mount_path = str(mount_dir)
    driver._connected = True

    mgr = VFSManager.get_instance()
    no_smbprotocol = {"smbprotocol": None, "smbclient": None, "spnego": None}
    with (
        patch.dict(sys.modules, no_smbprotocol),
        patch.object(VFSSessionCache, "get_or_connect", return_value=driver),
    ):
        fs, clean_path = mgr.get_fs("vfs://zip://::smb://user@nas.local:445/share/sub/pack.zip/")
        assert clean_path == ""
        assert "hello.txt" in fs.ls("", detail=False)
        assert fs.cat_file("hello.txt") == b"hi smb"

    mgr.close_archives_backed_by(smb_uri)
    assert len(mgr._fs_cache) == 0


def test_smb_chained_archive_raises_connection_error_when_unmounted(monkeypatch):
    from atbcmder.vfs.session_cache import VFSSessionCache

    monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda uri: None)
    monkeypatch.setattr(VFSSessionCache, "last_error", "mount failed")

    mgr = VFSManager.get_instance()
    no_smbprotocol = {"smbprotocol": None, "smbclient": None, "spnego": None}
    with patch.dict(sys.modules, no_smbprotocol):
        with pytest.raises(ConnectionError, match="mount failed"):
            mgr.get_fs("vfs://7zip://::smb://user@nas.local:445/share/pack.7z/")



def test_zip_url_parsing():
    mgr = VFSManager.get_instance()
    zip_url = "zip:///tmp/sample.zip!/docs/file.txt"
    parsed = mgr.parse_url(zip_url)
    assert parsed["scheme"] == "zip"
    assert parsed["archive_path"] == "/tmp/sample.zip"
    assert parsed["clean_path"] == "/docs/file.txt"
    assert parsed["cache_key"] == "zip:///tmp/sample.zip"

    mock_fs = MagicMock()
    with patch("fsspec.filesystem", return_value=mock_fs) as mock_fsspec:
        fs, clean_path = mgr.get_fs(zip_url)
        assert fs is mock_fs
        assert clean_path == "/docs/file.txt"
        mock_fsspec.assert_called_once_with("zip", fo="/tmp/sample.zip", skip_instance_cache=True)


def test_password_resolution():
    from atbcmder.vfs.session_cache import VFSSessionCache
    mgr = VFSManager.get_instance()
    smb_url = "vfs://smb://share@192.168.100.112:445/NASPool/temp"

    VFSSessionCache.register_temp_password(smb_url, "secret123")
    try:
        parsed = mgr.parse_url(smb_url)
        assert parsed["password"] == "secret123"
        assert parsed["fs_kwargs"]["password"] == "secret123"
    finally:
        # Use the public accessor method — no direct access to private _lock/_temp_passwords
        VFSSessionCache.register_temp_password(smb_url, "")  # clears to empty string


def test_clear_cache():
    mgr = VFSManager.get_instance()
    mock_fs = MagicMock()
    with patch("atbcmder.vfs.sftp_fsspec.ATBSFTPFileSystem", return_value=mock_fs):
        mgr.get_fs("vfs://sftp://user@example.com:22/home")
        assert len(mgr._fs_cache) == 1
        mgr.clear_cache()
        assert len(mgr._fs_cache) == 0
        mock_fs.close.assert_called_once()


# ---------------------------------------------------------------------------
# Regression test — Issue 4: join_vfs_uri preserves leading / in chained URIs
# ---------------------------------------------------------------------------

def test_join_vfs_uri_chained_preserves_slash():
    """Regression for Issue 4: join_vfs_uri must keep the leading / in the
    inner path of a zip://::sftp:// chain so fsspec resolves paths correctly.
    Without the fix, the path was lstrip'd, giving 'vfs://zip://sub::target'
    instead of 'vfs://zip:///sub::target'.
    """
    from atbcmder.vfs.vfs_manager import join_vfs_uri

    base = "vfs://zip://::sftp://host/archive.zip"
    result = join_vfs_uri(base, "subdir")
    # The inner path of the zip scheme must start with '/'
    inner = result[len("vfs://zip://"):]  # e.g. "/subdir::sftp://host/archive.zip"
    assert inner.startswith("/"), (
        f"join_vfs_uri inner path must start with '/'; got: {result!r}"
    )
    assert "subdir" in result
    assert "sftp://host/archive.zip" in result


def test_join_vfs_uri_chained_with_existing_path():
    """join_vfs_uri appends correctly when there is already an inner path."""
    from atbcmder.vfs.vfs_manager import join_vfs_uri

    base = "vfs://zip:///existing::sftp://host/archive.zip"
    result = join_vfs_uri(base, "child")
    assert "/existing/child" in result or "existing/child" in result
    assert "sftp://host/archive.zip" in result


def test_cloud_vfs_adapter_ls_raises_on_driver_error():
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter
    driver = MagicMock()
    driver.listdir.return_value = []
    driver.last_error = "Token expired or network error"
    adapter = CloudVFSAdapter(driver)

    with pytest.raises(OSError, match="Token expired or network error"):
        adapter.ls("/")


def test_cloud_vfs_adapter_invalidate_cache_delegates():
    from atbcmder.vfs.vfs_manager import CloudVFSAdapter
    driver = MagicMock()
    adapter = CloudVFSAdapter(driver)
    adapter.invalidate_cache("/test")
    driver.invalidate_cache.assert_called_once_with("/test")


def test_vfs_manager_cloud_get_fs_raises_when_unconnected(monkeypatch):
    from atbcmder.vfs.session_cache import VFSSessionCache
    monkeypatch.setattr(VFSSessionCache, "get_or_connect", lambda uri: None)
    monkeypatch.setattr(VFSSessionCache, "last_error", "OAuth failed")

    mgr = VFSManager.get_instance()
    with pytest.raises(ConnectionError, match="OAuth failed"):
        mgr.get_fs("vfs://gdrive://test@gmail.com/")
