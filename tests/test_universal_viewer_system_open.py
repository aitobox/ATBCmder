# tests/test_universal_viewer_system_open.py
from unittest.mock import patch
import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog

def test_universal_viewer_open_with_system(qtbot, tmp_path):
    sample_file = tmp_path / "binary.bin"
    sample_file.write_bytes(b"\x00\x01\x02\x03")

    viewer = UniversalViewerDialog(str(sample_file))
    qtbot.addWidget(viewer)

    with patch("PySide6.QtGui.QDesktopServices.openUrl") as mock_open:
        mock_open.return_value = True
        success = viewer.open_with_system()
        assert success is True
        mock_open.assert_called_once_with(QUrl.fromLocalFile(str(sample_file)))
