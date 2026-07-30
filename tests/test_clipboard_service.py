"""Unit tests for ClipboardService state machine."""

import sys
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from atbcmder.core.clipboard_service import ClipboardService
from atbcmder.platform.stub_finder import StubFinder


@pytest.fixture(scope="module", autouse=True)
def qapp():
    """Ensure QApplication instance exists for tests."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def test_clipboard_service_cut_state() -> None:
    """Test cut path tracking and clearing state."""
    service = ClipboardService(bridge=StubFinder())
    paths = ["/tmp/file1.txt"]
    service.cut(paths)

    assert "/tmp/file1.txt" in service.get_cut_paths()
    service.clear()
    assert "/tmp/file1.txt" not in service.get_cut_paths()


def test_clipboard_service_copy_emits_signal() -> None:
    """Test copy updates state and emits clipboard_changed signal."""
    mock_bridge = MagicMock()
    service = ClipboardService(bridge=mock_bridge)

    signal_received = []
    service.clipboard_changed.connect(lambda *args: signal_received.append(args))

    paths = ["/tmp/a.txt", "/tmp/b.txt"]
    service.copy(paths)

    mock_bridge.write_clipboard_files.assert_called_once_with(paths, cut=False)
    assert len(signal_received) >= 1
    assert service.get_cut_paths() == frozenset()


def test_clipboard_service_cut_emits_signal() -> None:
    """Test cut updates state and emits clipboard_changed signal."""
    mock_bridge = MagicMock()
    service = ClipboardService(bridge=mock_bridge)

    signal_received = []
    service.clipboard_changed.connect(lambda *args: signal_received.append(args))

    paths = ["/tmp/x.txt"]
    service.cut(paths)

    mock_bridge.write_clipboard_files.assert_called_once_with(paths, cut=True)
    assert len(signal_received) >= 1
    assert service.get_cut_paths() == frozenset(["/tmp/x.txt"])


def test_clipboard_service_copy_files_and_get_clipboard_state() -> None:
    """Test copy_files, paste_files, and get_clipboard_state methods."""
    mock_bridge = MagicMock()
    mock_bridge.read_clipboard_files.return_value = [("/tmp/file1.txt", False), ("/tmp/file2.txt", False)]
    service = ClipboardService(bridge=mock_bridge)

    service.copy_files(["/tmp/file1.txt", "/tmp/file2.txt"], cut=False)

    paths, is_cut = service.get_clipboard_state()
    assert paths == ["/tmp/file1.txt", "/tmp/file2.txt"]
    assert is_cut is False

    files_pasted_events = []
    service.files_pasted.connect(lambda paths, target, cut: files_pasted_events.append((paths, target, cut)))

    service.paste_files("/target/dir")

    assert len(files_pasted_events) == 1
    assert files_pasted_events[0] == (["/tmp/file1.txt", "/tmp/file2.txt"], "/target/dir", False)


def test_clipboard_service_paste_with_callback() -> None:
    """Test paste method with callback for move/copy actions."""
    mock_bridge = MagicMock()
    mock_bridge.read_clipboard_files.return_value = [("/tmp/cut.txt", True), ("/tmp/copy.txt", False)]
    service = ClipboardService(bridge=mock_bridge)

    callback_calls = []

    def callback(paths, dest, move):
        callback_calls.append((paths, dest, move))

    service.paste("/dest/folder", callback)

    assert len(callback_calls) == 2
    assert (["/tmp/copy.txt"], "/dest/folder", False) in callback_calls
    assert (["/tmp/cut.txt"], "/dest/folder", True) in callback_calls


def test_clipboard_service_paste_as_move() -> None:
    """Test paste_as_move forces move=True for all paths."""
    mock_bridge = MagicMock()
    mock_bridge.read_clipboard_files.return_value = [("/tmp/file1.txt", False)]
    service = ClipboardService(bridge=mock_bridge)

    callback_calls = []

    def callback(paths, dest, move):
        callback_calls.append((paths, dest, move))

    service.paste_as_move("/dest/folder", callback)

    assert callback_calls == [(["/tmp/file1.txt"], "/dest/folder", True)]


def test_clipboard_service_default_bridge_creation(monkeypatch) -> None:
    """Test __init__ creates appropriate default bridge based on platform."""
    monkeypatch.setattr(sys, "platform", "darwin")
    with patch("atbcmder.platform.macos_finder.MacOSFinder") as mock_macos_class:
        mock_macos_instance = MagicMock()
        mock_macos_class.return_value = mock_macos_instance
        service_darwin = ClipboardService()
        assert service_darwin.finder == mock_macos_instance

    monkeypatch.setattr(sys, "platform", "linux")
    with patch("atbcmder.platform.stub_finder.StubFinder") as mock_stub_class:
        mock_stub_instance = MagicMock()
        mock_stub_class.return_value = mock_stub_instance
        service_linux = ClipboardService()
        assert service_linux.finder == mock_stub_instance
