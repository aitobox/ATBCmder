"""Tests for Archive Virtual File System model loading."""
from pathlib import Path

import pytest


def test_vfs_path_parsing_and_loading(qtbot, tmp_path):
    import zipfile
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("folder1/", "")
        zf.writestr("folder1/file.txt", "content")

    model = FileSystemModel()
    vfs_path = f"vfs://{archive_path}/"
    model.navigate_to(vfs_path)

    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    entries = model.entries
    assert len(entries) > 0
    names = [e.name for e in entries]
    assert ".." in names
    assert "folder1" in names

    model.navigate_to(f"vfs://{archive_path}/folder1/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    names = [e.name for e in model.entries]
    assert "file.txt" in names


def test_vfs_tar_support(qtbot, tmp_path):
    import tarfile
    import io
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "test.tar"
    with tarfile.open(archive_path, 'w') as tf:
        info = tarfile.TarInfo(name="folder1/")
        info.type = tarfile.DIRTYPE
        tf.addfile(info)
        info2 = tarfile.TarInfo(name="folder1/file.txt")
        info2.size = 3
        tf.addfile(info2, io.BytesIO(b"abc"))

    model = FileSystemModel()
    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    names = [e.name for e in model.entries]
    assert "folder1" in names

    model.navigate_to(f"vfs://{archive_path}/folder1/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    names = [e.name for e in model.entries]
    assert "file.txt" in names


def test_vfs_invalid_path(qtbot):
    from atbcmder.core.fs_model import FileSystemModel

    model = FileSystemModel()
    errors = []
    model.load_error.connect(errors.append)

    model.navigate_to("vfs:///nonexistent/file.zip/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    assert len(errors) > 0 or len(model.entries) == 0


def test_vfs_unknown_format(qtbot, tmp_path):
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "test.unknown"
    archive_path.write_bytes(b"not a real archive")

    model = FileSystemModel()
    errors = []
    model.load_error.connect(errors.append)

    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    assert len(errors) > 0 or len(model.entries) == 0


def test_vfs_navigate_back_from_root(qtbot, tmp_path):
    """Navigating .. at VFS root should exit to the archive's physical parent."""
    import zipfile
    from pathlib import Path
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("file.txt", "content")

    model = FileSystemModel()
    vfs_path = f"vfs://{archive_path}/"
    model.navigate_to(vfs_path)
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    assert len(model.entries) > 0

    model.navigate_parent()
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    assert model.current_path == str(tmp_path)
    names = [e.name for e in model.entries]
    assert "test.zip" in names


def test_vfs_navigate_inside_subdirectory_and_back(qtbot, tmp_path):
    """Navigate into a VFS subdirectory, then .. back to VFS root."""
    import zipfile
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("folder1/", "")
        zf.writestr("folder1/file.txt", "content")
        zf.writestr("folder1/sub/", "")
        zf.writestr("folder1/sub/deep.txt", "deep")

    model = FileSystemModel()
    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    model.navigate_to(f"vfs://{archive_path}/folder1/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    names = [e.name for e in model.entries]
    assert "file.txt" in names
    assert "sub" in names

    model.navigate_parent()
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    assert model.current_path == f"vfs://{archive_path}/"
    names = [e.name for e in model.entries]
    assert "folder1" in names

    model.navigate_parent()
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)
    assert model.current_path == str(tmp_path)


def test_vfs_entry_paths_are_full_vfs_urls(qtbot, tmp_path):
    """Virtual entries should have full vfs:// paths so navigate_to works."""
    import zipfile
    from atbcmder.core.fs_model import FileSystemModel, FileEntry

    archive_path = tmp_path / "test.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("folder1/", "")
        zf.writestr("folder1/file.txt", "content")

    model = FileSystemModel()
    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    folder_entry = next(e for e in model.entries if e.name == "folder1")
    assert folder_entry.path == f"vfs://{archive_path}/folder1"
    assert folder_entry.is_dir

    parent_entry = next(e for e in model.entries if e.name == "..")
    assert parent_entry.path == f"vfs://{archive_path}/"


def test_vfs_navigate_to_via_activated_entry(qtbot, tmp_path):
    """Simulate activating an archive file entry by navigating to vfs://path/."""
    import zipfile
    from atbcmder.core.fs_model import FileSystemModel

    archive_path = tmp_path / "my_archive.zip"
    with zipfile.ZipFile(archive_path, 'w') as zf:
        zf.writestr("data.txt", "hello")

    model = FileSystemModel()
    # Simulate what _on_activated_entry does when Enter is pressed on a .zip file
    from atbcmder.core.archive_drivers import get_driver
    get_driver(str(archive_path))  # should not raise
    model.navigate_to(f"vfs://{archive_path}/")
    qtbot.waitUntil(lambda: model._loader is None or not model._loader.isRunning(), timeout=5000)

    names = [e.name for e in model.entries]
    assert "data.txt" in names
