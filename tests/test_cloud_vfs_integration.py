"""
Integration tests for cloud VFS scheme registration, URI parsing, and VFSManager integration.
"""

import pytest

from atbcmder.vfs.registry import list_schemes, get_driver
from atbcmder.vfs.base_network import parse_vfs_url
from atbcmder.vfs.connection_manager import ConnectionConfig
from atbcmder.vfs.vfs_manager import VFSManager


def test_driver_registry_contains_cloud_schemes():
    """Verify that both gdrive and dropbox schemes are registered."""
    schemes = list_schemes()
    assert "gdrive" in schemes
    assert "dropbox" in schemes
    assert get_driver("gdrive") is not None
    assert get_driver("dropbox") is not None


def test_parse_cloud_vfs_urls():
    """Verify that parse_vfs_url handles cloud drive URIs."""
    gdrive_url = "vfs://gdrive://user@gmail.com/MyFolder/file.pdf"
    parsed_g = parse_vfs_url(gdrive_url)
    assert parsed_g is not None
    assert parsed_g.scheme == "gdrive"
    assert parsed_g.user == "user@gmail.com"
    assert parsed_g.path == "/MyFolder/file.pdf"

    dropbox_url = "vfs://dropbox://corp@work.com/Documents/report.docx"
    parsed_d = parse_vfs_url(dropbox_url)
    assert parsed_d is not None
    assert parsed_d.scheme == "dropbox"
    assert parsed_d.user == "corp@work.com"
    assert parsed_d.path == "/Documents/report.docx"


def test_connection_config_cloud_uri():
    """Verify ConnectionConfig generates valid cloud vfs URIs."""
    conn_g = ConnectionConfig(label="GDrive", scheme="gdrive", user="user@gmail.com", remote_path="/")
    assert conn_g.uri == "vfs://gdrive://user@gmail.com/"

    conn_d = ConnectionConfig(label="Dropbox", scheme="dropbox", user="corp@work.com", remote_path="/Project")
    assert conn_d.uri == "vfs://dropbox://corp@work.com/Project"


def test_vfs_manager_parse_cloud_urls():
    """Verify VFSManager parses gdrive and dropbox URLs properly."""
    vm = VFSManager.get_instance()
    res_g = vm.parse_url("vfs://gdrive://user@gmail.com/docs")
    assert res_g["scheme"] == "gdrive"
    assert res_g["user"] == "user@gmail.com"
    assert res_g["clean_path"] == "/docs"

    res_d = vm.parse_url("vfs://dropbox://corp@work.com/files")
    assert res_d["scheme"] == "dropbox"
    assert res_d["user"] == "corp@work.com"
    assert res_d["clean_path"] == "/files"
