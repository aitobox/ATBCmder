"""Archives inside archives, and the filters by kind of file and size."""
from __future__ import annotations

import io
import os
import tarfile
import zipfile
from pathlib import Path

import pytest

from atbcmder.ui.universal_viewer import archive_trail
from atbcmder.ui.universal_viewer.archive_panel import ROLE_FULL_PATH, ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.archive_types import kind_of, shares_by_kind
from tests.viewer._loading import wait_loaded


def _zip(**members: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in members.items():
            archive.writestr(name.replace("__", "/").replace("_dot_", "."), data)
    return buffer.getvalue()


def _tar(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.fixture
def panel(qtbot) -> ArchiveInspectorPanel:
    widget = ArchiveInspectorPanel()
    qtbot.addWidget(widget)
    yield widget
    widget.cleanup()


def _names(panel: ArchiveInspectorPanel) -> list[str]:
    return [item.data(0, ROLE_FULL_PATH) for item in panel._all_items if not item.isHidden()]


def _settle(panel: ArchiveInspectorPanel, qtbot) -> None:
    qtbot.waitUntil(lambda: not panel._nested_job.is_running and not panel.is_loading, timeout=10_000)


def _load(panel: ArchiveInspectorPanel, path: Path, data: bytes) -> None:
    path.write_bytes(data)
    panel.load(str(path))
    wait_loaded(panel)


@pytest.fixture
def nested(tmp_path: Path) -> tuple[Path, bytes]:
    innermost = _zip(readme_dot_txt=b"hello")
    return tmp_path / "outer.zip", _zip(a_dot_txt=b"1", pkg__mid_dot_tgz=_tar("lib/inner.zip", innermost))


def test_descend_and_return(panel, nested, qtbot) -> None:
    _load(panel, *nested)
    assert panel.trail.isHidden()
    panel.open_member("pkg/mid.tgz")
    _settle(panel, qtbot)
    assert _names(panel) == ["lib/inner.zip"]
    panel.open_member("lib/inner.zip")
    _settle(panel, qtbot)
    assert _names(panel) == ["readme.txt"]
    assert [level.title for level in panel.trail.levels] == ["outer.zip", "mid.tgz", "inner.zip"]
    assert not panel.trail.isHidden() and panel.btn_browse_vfs.isHidden()
    assert panel._default_destination() == str(nested[0].parent)
    temp_dirs = [level.temp_dir for level in panel.trail.levels[1:]]
    assert all(os.path.isdir(folder) for folder in temp_dirs)

    panel.trail.label.linkActivated.emit("0")
    _settle(panel, qtbot)
    assert _names(panel) == ["a.txt", "pkg/mid.tgz"]
    assert panel.tree.currentItem().data(0, ROLE_FULL_PATH) == "pkg/mid.tgz"
    assert panel.trail.isHidden() and not panel.btn_browse_vfs.isHidden()
    assert not any(os.path.exists(folder) for folder in temp_dirs)


def test_back_button_and_preview_inside(panel, nested, qtbot) -> None:
    _load(panel, *nested)
    panel.open_member("pkg/mid.tgz")
    _settle(panel, qtbot)
    panel.open_member("lib/inner.zip")
    _settle(panel, qtbot)
    extracted = panel.preview_member("readme.txt", open_dialog=False)
    assert extracted and Path(extracted).read_bytes() == b"hello"
    panel.trail.btn_back.click()
    _settle(panel, qtbot)
    assert _names(panel) == ["lib/inner.zip"]


def test_loading_another_file_and_cleanup_remove_temporary_files(panel, nested, qtbot, tmp_path) -> None:
    for leave in (lambda: panel.load(str(tmp_path / "other.zip")), panel.cleanup):
        _load(panel, *nested)
        panel.open_member("pkg/mid.tgz")
        _settle(panel, qtbot)
        folder = panel.trail.levels[1].temp_dir
        leave()
        assert not os.path.exists(folder) and not panel.trail.is_nested


def test_depth_is_limited(panel, tmp_path, qtbot, monkeypatch) -> None:
    data = _zip(a_dot_txt=b"1")
    for _ in range(archive_trail.MAX_NESTING + 1):
        data = _zip(n_dot_zip=data)
    _load(panel, tmp_path / "deep.zip", data)
    for _ in range(archive_trail.MAX_NESTING):
        panel.open_member("n.zip")
        _settle(panel, qtbot)
    assert len(panel.trail.levels) == archive_trail.MAX_NESTING + 1
    panel.open_member("n.zip")
    _settle(panel, qtbot)
    assert len(panel.trail.levels) == archive_trail.MAX_NESTING + 1
    assert not panel.error_banner.isHidden()


def test_unpacked_size_is_limited(panel, tmp_path, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(archive_trail, "MAX_NESTED_BYTES", 1000)
    _load(panel, tmp_path / "a.zip", _zip(big_dot_zip=b"\0" * 5000))
    panel.open_member("big.zip")
    _settle(panel, qtbot)
    assert not panel.trail.is_nested and not panel.error_banner.isHidden()
    assert panel._preview_temp_dirs == []


def test_damaged_and_unsafe_members(panel, tmp_path, qtbot) -> None:
    _load(panel, tmp_path / "a.zip", _zip(bad_dot_zip=b"no archive"))
    panel.open_nested("../../evil.zip")
    _settle(panel, qtbot)
    assert not panel.trail.is_nested and not panel.error_banner.isHidden()
    panel.open_member("bad.zip")
    _settle(panel, qtbot)
    assert panel.trail.is_nested and not panel.error_banner.isHidden()
    panel.trail.btn_back.click()
    _settle(panel, qtbot)
    assert _names(panel) == ["bad.zip"]


def test_cancelled_descent_leaves_no_files(panel, nested, qtbot) -> None:
    _load(panel, *nested)
    panel.open_nested("pkg/mid.tgz")
    (folder,) = panel._preview_temp_dirs
    panel.cleanup()
    qtbot.wait(200)
    assert not os.path.exists(folder) and panel.trail.levels == []


# -- kinds ------------------------------------------------------------------

@pytest.mark.parametrize("name, kind", [
    ("a/b.PNG", "images"), ("x.mp4", "media"), ("x.pdf", "documents"), ("README.md", "documents"),
    ("m.py", "code"), ("c.json", "code"), ("x.tar.gz", "archives"), ("lib.so", "programs"),
    ("LICENSE", "others"), ("x.unknown", "others"), ("dir.py/file", "others")])
def test_kind_by_extension(name: str, kind: str) -> None:
    assert kind_of(name) == kind


def test_shares_ignore_folders_and_sort_by_size() -> None:
    entries = [("d", 999, 0, "", "", True), ("a.py", 1, 1, "", "", False),
               ("b.png", 50, 9, "", "", False), ("c.py", 2, 2, "", "", False)]
    assert [(s.kind, s.files, s.size) for s in shares_by_kind(entries)] == [("images", 1, 50), ("code", 2, 3)]


MIXED = {"img__a_dot_png": b"x" * 200_000, "img__b_dot_png": b"x", "src__a_dot_py": b"y" * 10, "n_dot_mp4": b"z"}


def test_filter_by_kind_and_size(panel, tmp_path) -> None:
    _load(panel, tmp_path / "a.zip", _zip(**MIXED))
    bar = panel.type_bar
    assert not bar.isHidden() and len(bar.bar._segments) == 3
    bar.chip("images").click()
    assert _names(panel) == ["img/a.png", "img/b.png"]
    bar.chip("code").click()
    assert _names(panel) == ["img/a.png", "img/b.png", "src/a.py"]
    bar.size_combo.setCurrentIndex(1)  # 100 KB and more
    assert _names(panel) == ["img/a.png"]
    bar.chip("images").click()
    assert _names(panel) == []
    bar.reset()
    panel.filter_edit.setText("img")
    bar.chip("media").click()
    assert _names(panel) == []


def test_filter_in_the_tree_keeps_parent_folders(panel, tmp_path) -> None:
    _load(panel, tmp_path / "a.zip", _zip(**MIXED))
    panel.set_view_mode(True)
    panel.type_bar.chip("code").click()
    visible = {item.data(0, ROLE_FULL_PATH) for item in panel._all_items if not item.isHidden()}
    assert {"src", "src/a.py"} <= visible and not {"img", "n.mp4"} & visible
    panel.set_view_mode(False)
    assert _names(panel) == ["src/a.py"]


def test_bar_starts_over_with_each_archive(panel, tmp_path) -> None:
    _load(panel, tmp_path / "a.zip", _zip(**MIXED))
    panel.type_bar.chip("images").click()
    _load(panel, tmp_path / "b.zip", _zip(only_dot_txt=b""))
    assert _names(panel) == ["only.txt"] and list(panel.type_bar._chips) == ["documents"]
    panel.retranslate_ui()
    panel.cleanup()
    assert panel.type_bar.isHidden()
