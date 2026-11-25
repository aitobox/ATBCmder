import os
import tempfile
import pytest
from PySide6.QtWidgets import QApplication

from atbcmder.ui.editor.window import EditorWindow


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_editor_save_preserves_executable_mode(qapp):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".sh") as f:
        f.write(b"#!/bin/sh\necho 'v1'\n")
        path = f.name

    try:
        os.chmod(path, 0o755)
        window = EditorWindow(filepath=path)
        window.code_editor.setPlainText("#!/bin/sh\necho 'v2'\n")
        saved = window.save_file()
        assert saved is True

        new_mode = os.stat(path).st_mode & 0o777
        assert new_mode == 0o755, f"Expected 0755, got {oct(new_mode)}"

        with open(path, "r", encoding="utf-8") as f_read:
            assert "v2" in f_read.read()
        window.close()
    finally:
        if os.path.exists(path):
            os.unlink(path)


def test_editor_save_preserves_symlink(qapp):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as f:
        f.write(b"original target content")
        target_path = f.name

    link_path = target_path + ".link"
    try:
        os.symlink(target_path, link_path)
        assert os.path.islink(link_path)

        window = EditorWindow(filepath=link_path)
        window.code_editor.setPlainText("updated content via link")
        saved = window.save_file()
        assert saved is True

        # Verify link is STILL a symlink
        assert os.path.islink(link_path), "Symlink should not be replaced with a regular file"

        # Verify content was written to the underlying real file
        with open(target_path, "r", encoding="utf-8") as f_target:
            assert f_target.read() == "updated content via link"
        window.close()
    finally:
        if os.path.exists(link_path):
            os.unlink(link_path)
        if os.path.exists(target_path):
            os.unlink(target_path)
