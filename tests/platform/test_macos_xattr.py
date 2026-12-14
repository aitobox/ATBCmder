"""Tests for macOS extended attributes and network filesystem detection."""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

from atbcmder.platform.macos_xattr import (
    DANGEROUS_XATTRS,
    MAX_XATTR_SIZE_BYTES,
    copy_xattrs,
    has_xattr_support,
    is_network_filesystem,
)
from atbcmder.core.copy_options import CopyOptions
from atbcmder.worker.io_engine import ProcessIOEngine
from tests._platform import macos_only


def test_is_network_filesystem_uri_and_vfs():
    """Verify URI schemes and VFS paths are detected as network/remote."""
    assert is_network_filesystem("vfs:///archive.zip/file.txt") is True
    assert is_network_filesystem("smb://192.168.1.100/share") is True
    assert is_network_filesystem("nfs://nas/data") is True
    assert is_network_filesystem("afp://macmini/share") is True
    assert is_network_filesystem("webdav://cloud.example.com/files") is True
    assert is_network_filesystem("cifs://server/pool") is True
    assert is_network_filesystem("sftp://remote/path") is True


def test_is_network_filesystem_windows_unc():
    """Verify Windows UNC paths are detected."""
    assert is_network_filesystem(r"\\192.168.1.50\share\doc.pdf") is True


def test_is_network_filesystem_local_paths(tmp_path):
    """Verify local filesystems are recognized as local (not network)."""
    assert is_network_filesystem(str(tmp_path)) is False
    assert is_network_filesystem("/") is False
    assert is_network_filesystem("") is False
    assert is_network_filesystem(None) is False  # type: ignore[arg-type]


@macos_only("statfs f_fstypename")
def test_is_network_filesystem_real_or_mock_darwin(tmp_path):
    """Test statfs-based network detection on Darwin."""
    # Test real mount if present
    if os.path.exists("/Volumes/NASPool"):
        assert is_network_filesystem("/Volumes/NASPool") is True
        assert is_network_filesystem("/Volumes/NASPool/nonexistent_child.txt") is True

    # Test mocked statfs indicating network mount
    with patch("atbcmder.platform.macos_xattr._statfs") as mock_statfs:
        if mock_statfs is not None:
            def fake_statfs(path_bytes, st_ref):
                st = st_ref._obj
                st.f_fstypename = b"smbfs"
                st.f_flags = 0  # MNT_LOCAL (0x1000) not set
                return 0

            mock_statfs.side_effect = fake_statfs
            assert is_network_filesystem(str(tmp_path)) is True

            # Test mocked statfs indicating local APFS mount
            def fake_statfs_local(path_bytes, st_ref):
                st = st_ref._obj
                st.f_fstypename = b"apfs"
                st.f_flags = 0x1000  # MNT_LOCAL
                return 0

            mock_statfs.side_effect = fake_statfs_local
            assert is_network_filesystem(str(tmp_path)) is False


def test_darwin_statfs64_symbol_resolution():
    """Verify that on Darwin, _statfs is resolved to a 64-bit statfs function."""
    if sys.platform == "darwin":
        from atbcmder.platform.macos_xattr import _statfs
        assert _statfs is not None
        assert callable(_statfs)


def test_copy_xattrs_skips_network_destination(tmp_path):
    """Verify copy_xattrs aborts immediately when destination is a network share."""
    src = tmp_path / "src.txt"
    src.write_text("hello")
    dest = tmp_path / "dest.txt"
    dest.write_text("world")

    with patch("atbcmder.platform.macos_xattr.is_network_filesystem", return_value=True), \
         patch("atbcmder.platform.macos_xattr._xattr") as mock_xattr:
        copy_xattrs(str(src), str(dest))
        # mock_xattr should never be called when destination is network
        mock_xattr.listxattr.assert_not_called()
        mock_xattr.setxattr.assert_not_called()


def test_copy_xattrs_filters_dangerous_and_oversized_attributes(tmp_path):
    """Verify dangerous attributes and oversized attributes are never written."""
    src = tmp_path / "photo.jpg"
    src.write_text("photo data")
    dest = tmp_path / "photo_copy.jpg"
    dest.write_text("photo copy")

    mock_xattr = MagicMock()
    mock_xattr.listxattr.return_value = [
        "com.apple.ResourceFork",
        "com.apple.FinderInfo",
        "com.apple.provenance",
        "com.apple.metadata:kMDItemFinderComment",
        "user.huge_attribute",
    ]

    def fake_getxattr(path, name, symlink=True):
        if name == "user.huge_attribute":
            return b"A" * (MAX_XATTR_SIZE_BYTES + 100)
        return b"safe_comment_data"

    mock_xattr.getxattr.side_effect = fake_getxattr

    with patch("atbcmder.platform.macos_xattr._HAS_XATTR", True), \
         patch("atbcmder.platform.macos_xattr._xattr", mock_xattr), \
         patch("atbcmder.platform.macos_xattr.is_network_filesystem", return_value=False):
        copy_xattrs(str(src), str(dest))

    # Dangerous attributes must not be set
    called_names = [call[0][1] for call in mock_xattr.setxattr.call_args_list]
    for dang in ["com.apple.ResourceFork", "com.apple.FinderInfo", "com.apple.provenance"]:
        assert dang not in called_names
    assert "user.huge_attribute" not in called_names

    # Safe attribute should be set
    assert "com.apple.metadata:kMDItemFinderComment" in called_names


def test_io_engine_skips_xattrs_when_remote(tmp_path):
    """Verify ProcessIOEngine does not attempt to copy xattrs when is_remote is True."""
    src = tmp_path / "test.dat"
    src.write_bytes(b"content")
    dest = tmp_path / "test_copy.dat"

    engine = ProcessIOEngine(is_remote=True)
    options = CopyOptions(copy_attributes=True)

    with patch("atbcmder.platform.macos_xattr.copy_xattrs") as mock_copy_xattrs:
        ok, msg = engine.copy_path(str(src), str(dest), options)
        assert ok is True
        mock_copy_xattrs.assert_not_called()
