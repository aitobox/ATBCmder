"""Unit tests for FinderBridge protocol and StubFinder implementation."""

from unittest.mock import MagicMock, patch
from PySide6.QtCore import QUrl
from atbcmder.platform.finder_bridge import FinderBridge
from atbcmder.platform.stub_finder import StubFinder


def test_stub_finder_protocol_conformance() -> None:
    """Test that StubFinder satisfies the FinderBridge protocol."""
    finder = StubFinder()
    assert isinstance(finder, FinderBridge)


def test_read_clipboard_files_empty_when_no_clipboard() -> None:
    """Test read_clipboard_files returns empty list when clipboard is None."""
    finder = StubFinder()
    with patch("PySide6.QtWidgets.QApplication.clipboard", return_value=None):
        assert finder.read_clipboard_files() == []


def test_read_clipboard_files_empty_when_no_urls() -> None:
    """Test read_clipboard_files returns empty list when mimeData has no URLs."""
    finder = StubFinder()
    mock_clipboard = MagicMock()
    mock_mime = MagicMock()
    mock_mime.hasUrls.return_value = False
    mock_clipboard.mimeData.return_value = mock_mime

    with patch("PySide6.QtWidgets.QApplication.clipboard", return_value=mock_clipboard):
        assert finder.read_clipboard_files() == []


def test_read_clipboard_files_with_local_urls() -> None:
    """Test read_clipboard_files parses local URLs from mimeData."""
    finder = StubFinder()
    mock_clipboard = MagicMock()
    mock_mime = MagicMock()
    mock_mime.hasUrls.return_value = True

    url_local = QUrl.fromLocalFile("/tmp/test_file.txt")
    url_remote = QUrl("https://example.com/file.txt")

    mock_mime.urls.return_value = [url_local, url_remote]
    mock_clipboard.mimeData.return_value = mock_mime

    with patch("PySide6.QtWidgets.QApplication.clipboard", return_value=mock_clipboard):
        result = finder.read_clipboard_files()
        assert result == [("/tmp/test_file.txt", False)]


def test_write_clipboard_files_creates_fresh_mime(tmp_path) -> None:
    """Test write_clipboard_files creates fresh QMimeData and sets existing file URLs."""
    finder = StubFinder()
    test_file = tmp_path / "sample.txt"
    test_file.write_text("hello")

    mock_clipboard = MagicMock()

    with patch("PySide6.QtWidgets.QApplication.clipboard", return_value=mock_clipboard):
        finder.write_clipboard_files([str(test_file), "/nonexistent/file.txt"])

        mock_clipboard.setMimeData.assert_called_once()
        mime_arg = mock_clipboard.setMimeData.call_args[0][0]

        urls = mime_arg.urls()
        assert len(urls) == 1
        assert urls[0].toLocalFile() == str(test_file)


def test_get_file_icon_pixmap_returns_none() -> None:
    """Test get_file_icon_pixmap returns None in stub implementation."""
    finder = StubFinder()
    assert finder.get_file_icon_pixmap("/tmp/test.txt") is None


def test_register_services_runs() -> None:
    """Test register_services does nothing without raising errors."""
    finder = StubFinder()
    mock_app = MagicMock()
    finder.register_services(mock_app)
