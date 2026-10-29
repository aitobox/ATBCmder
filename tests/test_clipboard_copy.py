"""Clipboard copies must preserve original files and resolve names before IO."""
from pathlib import Path

import pytest


def test_same_directory_copy_custom_name(tmp_path: Path) -> None:
    from atbcmder.core.clipboard_copy import plan_clipboard_copy
    source = tmp_path / "note.txt"
    source.write_text("original")
    plan = plan_clipboard_copy([str(source)], str(tmp_path), lambda *args: ("mine.txt", False))
    assert plan == {str(source): str(tmp_path / "mine.txt")}
    assert list(tmp_path.iterdir()) == [source]


def test_batch_auto_reserves_other_sources(tmp_path: Path) -> None:
    from atbcmder.core.clipboard_copy import plan_clipboard_copy
    a, b, dest = (tmp_path / p for p in ("a", "b", "dest"))
    for directory in (a, b, dest):
        directory.mkdir()
    sources = [a / "f.txt", b / "f.txt", a / "f (1).txt"]
    for path in [*sources, dest / "f.txt"]:
        path.write_text("data")
    calls = []

    def resolve(*args: object) -> tuple[str, bool]:
        calls.append(args)
        return "ignored.txt", True

    plan = plan_clipboard_copy(list(map(str, sources)), str(dest), resolve)
    assert plan == {str(sources[0]): str(dest / "f (2).txt"), str(sources[1]): str(dest / "f (3).txt"), str(sources[2]): str(dest / "f (1).txt")}
    assert len(calls) == 1


def test_cancelling_second_conflict_does_not_copy(tmp_path: Path) -> None:
    from atbcmder.core.clipboard_copy import plan_clipboard_copy
    sources = [tmp_path / "a.txt", tmp_path / "b.txt"]
    for source in sources:
        source.write_text("original")
    answers = iter([("chosen.txt", False), None])
    assert plan_clipboard_copy(list(map(str, sources)), str(tmp_path), lambda *args: next(answers)) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.txt", "b.txt"]


@pytest.mark.parametrize("name", ["", ".", "..", "../escape", "/escape", "a/b", "a\\b", "bad\0name", "a.txt"])
def test_invalid_custom_names_rejected(tmp_path: Path, name: str) -> None:
    from atbcmder.core.clipboard_copy import plan_clipboard_copy
    source = tmp_path / "a.txt"
    source.touch()
    with pytest.raises(ValueError):
        plan_clipboard_copy([str(source)], str(tmp_path), lambda *args: (name, False))


def test_dotted_directory_and_dangling_link(tmp_path: Path) -> None:
    from atbcmder.core.clipboard_copy import plan_clipboard_copy
    folder = tmp_path / "project.v1"
    folder.mkdir()
    (tmp_path / "project.v1 (1)").symlink_to(tmp_path / "missing")
    seen = []

    def resolve(source: str, suggestion: str, reserved: set[str]) -> tuple[str, bool]:
        seen.append(suggestion)
        return suggestion, False

    plan = plan_clipboard_copy([str(folder)], str(tmp_path), resolve)
    assert seen == ["project.v1 (2)"]
    assert plan == {str(folder): str(tmp_path / "project.v1 (2)")}


def test_worker_copies_directly_to_new_name(tmp_path: Path, qapp: object) -> None:
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions
    source = tmp_path / "a.txt"
    source.write_text("original")
    dest = tmp_path / "a (1).txt"
    worker = CopyMoveWorker([str(source)], str(tmp_path), options=CopyOptions(), destinations={str(source): str(dest)})
    results = []
    worker.finished.connect(lambda *args: results.append(args))
    worker.run()
    assert results[0][0] is True
    assert source.read_text() == dest.read_text() == "original"


@pytest.mark.parametrize("kind", ["file", "directory", "link"])
def test_worker_never_replaces_late_arriving_target(tmp_path: Path, qapp: object, kind: str) -> None:
    from atbcmder.core.file_ops import CopyMoveWorker
    source, dest = tmp_path / "source", tmp_path / "target"
    if kind == "directory":
        source.mkdir()
        (source / "child").write_text("source")
        dest.mkdir()
        (dest / "child").write_text("keep")
    elif kind == "link":
        source.symlink_to("missing-source")
        dest.symlink_to("missing-target")
    else:
        source.write_text("source")
        dest.write_text("keep")
    worker = CopyMoveWorker([str(source)], str(tmp_path), destinations={str(source): str(dest)})
    results = []
    worker.finished.connect(lambda *args: results.append(args))
    worker.run()
    assert results[0][0] is False
    if kind == "directory":
        assert (dest / "child").read_text() == "keep"
    elif kind == "link":
        assert dest.readlink() == Path("missing-target")
    else:
        assert dest.read_text() == "keep"


def test_worker_preserves_empty_folder_and_symlink(tmp_path: Path, qapp: object) -> None:
    from atbcmder.core.file_ops import CopyMoveWorker
    folder, link = tmp_path / "empty.v1", tmp_path / "link"
    folder.mkdir()
    link.symlink_to("missing")
    destinations = {str(folder): str(tmp_path / "empty.v1 (1)"), str(link): str(tmp_path / "link (1)")}
    worker = CopyMoveWorker(list(destinations), str(tmp_path), destinations=destinations)
    worker.run()
    assert (tmp_path / "empty.v1 (1)").is_dir()
    assert (tmp_path / "link (1)").readlink() == Path("missing")


def test_worker_exclusive_open_blocks_race(tmp_path: Path, qapp: object, monkeypatch) -> None:
    import builtins
    from atbcmder.core.file_ops import CopyMoveWorker
    source, dest = tmp_path / "source.txt", tmp_path / "copy.txt"
    source.write_text("source")
    real_open = builtins.open

    def racing_open(path, mode="r", *args, **kwargs):
        if str(path) == str(dest) and "b" in mode:
            with real_open(dest, "w") as handle:
                handle.write("arrived during copy")
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", racing_open)
    worker = CopyMoveWorker([str(source)], str(tmp_path), destinations={str(source): str(dest)})
    results = []
    worker.finished.connect(lambda *args: results.append(args))
    worker.run()
    assert results[0][0] is False
    assert dest.read_text() == "arrived during copy"
    assert source.read_text() == "source"


def test_worker_cancelled_copy_leaves_source(tmp_path: Path, qapp: object) -> None:
    from atbcmder.core.file_ops import CopyMoveWorker
    source, dest = tmp_path / "source.txt", tmp_path / "copy.txt"
    source.write_text("source")
    worker = CopyMoveWorker([str(source)], str(tmp_path), destinations={str(source): str(dest)})
    worker.cancel()
    results = []
    worker.finished.connect(lambda *args: results.append(args))
    worker.run()
    assert results[0][0] is False
    assert not dest.exists()
    assert source.read_text() == "source"


def test_clipboard_integration_custom_copy(qtbot, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QWidget, QDialog
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    parent = QWidget()
    qtbot.addWidget(parent)
    results = []

    def start(worker, title):
        worker.finished.connect(lambda *args: results.append(args))
        worker.run()

    parent._start_copy_move_worker = start
    source = tmp_path / "source.txt"
    source.write_text("contents")

    def confirm(dialog):
        dialog.name_edit.setText("custom.txt")
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(PasteRenameDialog, "exec", confirm)
    MainWindow._execute_clipboard_paste(parent, [str(source)], str(tmp_path), False)
    assert results[0][0] is True
    assert (tmp_path / "custom.txt").read_text() == source.read_text() == "contents"


def test_clipboard_integration_cancel_starts_nothing(qtbot, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QWidget, QDialog
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    parent = QWidget()
    qtbot.addWidget(parent)
    source = tmp_path / "source.txt"
    source.write_text("contents")
    monkeypatch.setattr(PasteRenameDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    MainWindow._execute_clipboard_paste(parent, [str(source)], str(tmp_path), False)
    assert list(tmp_path.iterdir()) == [source]


def test_cancelled_rename_dialog_is_disposed(qtbot, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QWidget, QDialog
    from atbcmder.ui.main_window import MainWindow
    from atbcmder.ui.paste_rename_dialog import PasteRenameDialog
    parent = QWidget()
    qtbot.addWidget(parent)
    source = tmp_path / "source.txt"
    source.touch()
    monkeypatch.setattr(PasteRenameDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    MainWindow._execute_clipboard_paste(parent, [str(source)], str(tmp_path), False)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert parent.findChildren(PasteRenameDialog) == []


@pytest.mark.parametrize("sources,dest,move", [(["/source"], "/dest", True), (["vfs://archive/file"], "/dest", False), (["/source"], "vfs://host/dest", False)])
def test_move_and_virtual_dispatch_unchanged(sources, dest, move) -> None:
    from types import SimpleNamespace
    from atbcmder.ui.main_window import MainWindow
    received = []
    parent = SimpleNamespace(_execute_copy_move=lambda *args: received.append(args))
    MainWindow._execute_clipboard_paste(parent, sources, dest, move)
    assert received == [(sources, dest, move)]


@pytest.mark.parametrize("names", [("File.txt", "file.txt"), ("caf\u00e9.txt", "cafe\u0301.txt")])
def test_macos_equivalent_names_in_same_batch(tmp_path: Path, monkeypatch, names) -> None:
    import sys
    import atbcmder.core.clipboard_copy as module
    monkeypatch.setattr(sys, "platform", "darwin")
    source_dirs = [tmp_path / "a", tmp_path / "b"]
    dest = tmp_path / "dest"
    dest.mkdir()
    sources = []
    for directory, name in zip(source_dirs, names):
        directory.mkdir()
        path = directory / name
        path.write_text(name)
        sources.append(str(path))
    calls = []

    def resolve(source: str, suggestion: str, reserved: set[str]) -> tuple[str, bool]:
        calls.append(source)
        return suggestion, True

    plan = module.plan_clipboard_copy(sources, str(dest), resolve)
    assert calls == [sources[1]]
    assert plan[sources[0]] == str(dest / names[0])
    assert plan[sources[1]] == str(dest / (names[1][:-4] + " (1).txt"))


@pytest.mark.parametrize("directory", [False, True])
def test_late_collision_reports_failure_instead_of_silent_skip(tmp_path: Path, qapp: object, monkeypatch, directory: bool) -> None:
    import os
    from atbcmder.core.file_ops import CopyMoveWorker
    from atbcmder.core.copy_options import CopyOptions
    source, dest = tmp_path / "source", tmp_path / "copy"
    if directory:
        source.mkdir()
        (source / "child").write_text("source")
    else:
        source.write_text("source")
    real_lexists = os.path.lexists

    def racing_check(path):
        result = real_lexists(path)
        if str(path) == str(dest) and not result:
            if directory:
                dest.mkdir()
                (dest / "child").write_text("keep")
            else:
                dest.write_text("keep")
        return result

    monkeypatch.setattr(os.path, "lexists", racing_check)
    worker = CopyMoveWorker([str(source)], str(tmp_path), options=CopyOptions(), destinations={str(source): str(dest)})
    results = []
    worker.finished.connect(lambda *args: results.append(args))
    worker.run()
    assert results[0][0] is False
    assert (dest / "child" if directory else dest).read_text() == "keep"
