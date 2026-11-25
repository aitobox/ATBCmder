"""Unit tests for MacOSFinder implementation."""

import os
import sys
import pytest
from unittest.mock import MagicMock

from PySide6.QtGui import QPixmap
from atbcmder.platform.finder_bridge import FinderBridge
from atbcmder.platform.macos_finder import HAS_APPKIT, MacOSFinder


def test_macos_finder_instantiation() -> None:
    """Test that MacOSFinder can be instantiated on any platform."""
    finder = MacOSFinder()
    assert finder is not None


def test_macos_finder_protocol_conformance() -> None:
    """Test MacOSFinder conforms to FinderBridge protocol."""
    finder = MacOSFinder()
    assert isinstance(finder, FinderBridge)


def test_read_clipboard_files_returns_list() -> None:
    """Test read_clipboard_files returns a list of tuples without crashing."""
    finder = MacOSFinder()
    res = finder.read_clipboard_files()
    assert isinstance(res, list)


def test_write_clipboard_files_runs(tmp_path) -> None:
    """Test write_clipboard_files updates pasteboard cleanly without touching host clipboard."""
    from unittest.mock import patch

    finder = MacOSFinder()
    test_file = tmp_path / "test.txt"
    test_file.write_text("content")

    if HAS_APPKIT:
        mock_pb = MagicMock()
        with patch("atbcmder.platform.macos_finder.NSPasteboard") as mock_pb_cls:
            mock_pb_cls.generalPasteboard.return_value = mock_pb

            finder.write_clipboard_files([str(test_file)], cut=True)
            mock_pb.clearContents.assert_called_once()
            mock_pb.writeObjects_.assert_called_once()
            written_urls = mock_pb.writeObjects_.call_args[0][0]
            assert len(written_urls) == 1
            assert os.path.realpath(written_urls[0].path()) == os.path.realpath(str(test_file))
            mock_pb.setString_forType_.assert_called_once_with("Y", "org.nspasteboard.CutBuffer")

            mock_pb.reset_mock()
            finder.write_clipboard_files([str(test_file)], cut=False)
            mock_pb.clearContents.assert_called_once()
            mock_pb.writeObjects_.assert_called_once()
            mock_pb.setString_forType_.assert_not_called()
    else:
        with patch("atbcmder.platform.stub_finder.StubFinder.write_clipboard_files") as mock_stub_write:
            finder.write_clipboard_files([str(test_file)], cut=True)
            finder.write_clipboard_files([str(test_file)], cut=False)
            assert mock_stub_write.call_count == 2
            assert mock_stub_write.call_args_list[0].args == ([str(test_file)], True)
            assert mock_stub_write.call_args_list[1].args == ([str(test_file)], False)


def test_get_file_icon_pixmap_nonexistent() -> None:
    """Test get_file_icon_pixmap returns None for non-existent paths."""
    finder = MacOSFinder()
    assert finder.get_file_icon_pixmap("/nonexistent/path/file.txt") is None


def test_get_file_icon_pixmap_valid_file(qapp, tmp_path) -> None:
    """Test get_file_icon_pixmap returns QPixmap or None for valid file depending on AppKit."""
    finder = MacOSFinder()
    test_file = tmp_path / "test.txt"
    test_file.write_text("hello")

    icon = finder.get_file_icon_pixmap(str(test_file), size=32)
    if HAS_APPKIT:
        assert isinstance(icon, QPixmap)
        assert not icon.isNull()
    else:
        assert icon is None


def test_register_services() -> None:
    """Test register_services runs without crashing."""
    finder = MacOSFinder()
    assert finder._service_handler is None
    mock_app = MagicMock()
    finder.register_services(mock_app)
    if HAS_APPKIT:
        assert finder._service_handler is not None


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS specific test")
def test_macos_appkit_integration(qapp, tmp_path) -> None:
    """Test PyObjC pasteboard and icon functionality on macOS."""
    pytest.importorskip("AppKit")

    finder = MacOSFinder()
    test_file = tmp_path / "macos_test.txt"
    test_file.write_text("macos clipboard test")
    real_path = os.path.realpath(str(test_file))

    # Write copy to clipboard
    finder.write_clipboard_files([str(test_file)], cut=False)
    read_items = finder.read_clipboard_files()
    assert (real_path, False) in read_items

    # Write cut to clipboard
    finder.write_clipboard_files([str(test_file)], cut=True)
    read_items_cut = finder.read_clipboard_files()
    assert (real_path, True) in read_items_cut

    # Get icon
    pixmap = finder.get_file_icon_pixmap(str(test_file), size=16)
    assert isinstance(pixmap, QPixmap)
    assert not pixmap.isNull()
