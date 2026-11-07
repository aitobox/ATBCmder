import pytest
import shiboken6
from PySide6.QtCore import Qt, QCoreApplication
from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog


def test_universal_viewer_deleted_on_close(qtbot, tmp_path):
    test_file = tmp_path / "sample.txt"
    test_file.write_text("Hello memory test")

    viewer = UniversalViewerDialog(str(test_file))
    qtbot.addWidget(viewer)
    viewer.show()
    assert shiboken6.isValid(viewer)

    viewer.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(viewer)


def test_editor_window_deleted_on_close(qtbot, tmp_path):
    from atbcmder.ui.editor.window import EditorWindow

    test_file = tmp_path / "sample_edit.txt"
    test_file.write_text("Editor content")

    editor = EditorWindow(str(test_file))
    qtbot.addWidget(editor)
    editor.show()
    assert shiboken6.isValid(editor)

    editor.close()
    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(editor)


def test_modal_dialog_destroyed_after_exec(qtbot):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.copy_dialog import CopyDialog

    parent = QWidget()
    initial_children = len(parent.children())

    dlg = CopyDialog(["/fake/path"], "/dest", parent=parent)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()
    if shiboken6.isValid(dlg):
        dlg.deleteLater()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_sync_dirs_dialog_deleted_on_close(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.sync_dirs_dlg import SyncDirsDialog

    parent = QWidget()
    initial_children = len(parent.children())

    d1 = tmp_path / "dir1"
    d2 = tmp_path / "dir2"
    d1.mkdir()
    d2.mkdir()

    dlg = SyncDirsDialog(str(d1), str(d2), parent=parent)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_multi_rename_dialog_deleted_on_close(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import QTimer
    from atbcmder.ui.multi_rename import MultiRenameDialog

    parent = QWidget()
    initial_children = len(parent.children())

    f = tmp_path / "file.txt"
    f.write_text("content")

    dlg = MultiRenameDialog([str(f)], parent=parent)
    QTimer.singleShot(50, dlg.reject)
    dlg.exec()

    QCoreApplication.sendPostedEvents()
    QCoreApplication.processEvents()

    assert not shiboken6.isValid(dlg)
    assert len(parent.children()) == initial_children


def test_repeated_viewer_and_dialog_churn_no_leak(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.universal_viewer.dialog import UniversalViewerDialog
    from atbcmder.platform.macos_memory import compact_memory

    parent = QWidget()
    initial_child_count = len(parent.children())

    f = tmp_path / "test.txt"
    f.write_text("Test content\n" * 100)

    for _ in range(10):
        v = UniversalViewerDialog(str(f), parent=parent)
        v.show()
        v.close()
        QCoreApplication.sendPostedEvents()
        QCoreApplication.processEvents()

    compact_memory()
    QCoreApplication.processEvents()
    assert len(parent.children()) == initial_child_count


def test_secondary_dialogs_deleted_on_close(qtbot):
    """Verify OptionsDialog and secondary standalone dialogs have WA_DeleteOnClose enabled."""
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QWidget
    from atbcmder.ui.options.options_dialog import OptionsDialog
    from atbcmder.ui.paywall_dialog import PaywallDialog
    from atbcmder.ui.permission_onboarding import PermissionOnboardingDialog
    from atbcmder.ui.tutorial.tutorial_welcome_dialog import TutorialWelcomeDialog
    from atbcmder.ui.export_config_dialog import ExportConfigDialog

    parent = QWidget()
    for cls in (OptionsDialog, PaywallDialog, PermissionOnboardingDialog, TutorialWelcomeDialog):
        dlg = cls(parent)
        assert dlg.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose), f"{cls.__name__} missing WA_DeleteOnClose"
        dlg.close()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        assert not shiboken6.isValid(dlg), f"{cls.__name__} was not destroyed on close"

    # Value-returning dialog destroyed via finally: dlg.deleteLater()
    exp_dlg = ExportConfigDialog(parent)
    try:
        assert exp_dlg.target_path.endswith("atbcmder-config.zip")
    finally:
        exp_dlg.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()
    assert not shiboken6.isValid(exp_dlg)


def test_i18n_weak_method_auto_cleanup_on_widget_destruction(qapp):
    """Verify on_language_changed uses WeakMethod so unreferenced widgets are auto-collected."""
    import gc
    import weakref
    from PySide6.QtWidgets import QWidget
    from atbcmder.core import i18n

    class TransientWidget(QWidget):
        def retranslate_ui(self, _lang: str = "") -> None:
            pass

    baseline_count = len(i18n._subscribers)
    w = TransientWidget()
    w_ref = weakref.ref(w)

    # Subscribe bound method WITHOUT calling the returned unsubscribe function
    i18n.on_language_changed(w.retranslate_ui)
    assert len(i18n._subscribers) == baseline_count + 1

    # Drop strong reference to widget
    del w
    gc.collect()

    assert w_ref() is None, "Widget should be garbage-collected even without explicit unsubscribe"
    assert len(i18n._subscribers) == baseline_count, "Dead WeakMethod should be automatically pruned"


def test_disk_tree_model_breaks_reference_cycles_on_reset_and_close(qapp):
    """Verify DiskTreeNode parent<->children reference cycles are broken on reset and close."""
    import weakref
    from PySide6.QtCore import QEvent
    from atbcmder.core.atbsys.schemas import AnalyzeNode, AnalyzeTree
    from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel

    panel = DiskAnalyzePanel()
    tree = AnalyzeTree(
        root="/tmp/test",
        total_bytes=1000,
        nodes=[
            AnalyzeNode(
                path="/tmp/test/dir_a",
                bytes=600,
                is_file=False,
                children=[
                    AnalyzeNode(path="/tmp/test/dir_a/file_1.txt", bytes=600, is_file=True),
                ],
            ),
        ],
    )
    panel.set_tree_data(tree)
    first_child = panel.tree_model.root_node.children[0]
    grand_child = first_child.children[0]
    assert grand_child.parent is first_child

    first_ref = weakref.ref(first_child)
    grand_ref = weakref.ref(grand_child)
    del first_child
    del grand_child

    panel.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()

    # Even without cyclic gc.collect(), cycle-breaking must have freed the nodes immediately
    assert first_ref() is None
    assert grand_ref() is None


def test_thumbnail_manager_caches_qicon_in_lru(qtbot, tmp_path):
    """Verify _thumbnail_for_entry returns cached QIcon instance without per-call QIcon wrapper allocation."""
    from PySide6.QtGui import QImage
    from atbcmder.core.fs_model import FileEntry, _get_thumb_mgr, _thumbnail_for_entry

    img_path = tmp_path / "photo.png"
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(0xFF34C759)
    img.save(str(img_path))

    entry = FileEntry(filepath=str(img_path))

    # Thumbnails decode in the background (issue #126); wait for the first one.
    with qtbot.waitSignal(_get_thumb_mgr().thumbnail_ready, timeout=5000):
        _thumbnail_for_entry(entry)
    icon1 = _thumbnail_for_entry(entry)
    icon2 = _thumbnail_for_entry(entry)
    assert icon1 is not None
    assert icon1 is icon2
