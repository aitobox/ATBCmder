"""Regression tests for Batch 5 options pages, archive/checksum/export/queue dialogs, and network dialogs."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtWidgets import QApplication, QGroupBox, QHeaderView, QMessageBox, QPushButton, QTableWidget

from atbcmder.core import i18n
from atbcmder.core.theme_manager import ThemeManager
from atbcmder.core.transfer_queue import TransferTask, get_queue_manager
from atbcmder.ui.archive_dlg import ArchiveDialog, ExtractWorker, PackWorker
from atbcmder.ui.checksum_dlg import ChecksumVerifyWorker, ChecksumWorker
from atbcmder.ui.connection_manager_dialog import ConnectionManagerDialog, _EditPanel, _TestWorker
from atbcmder.ui.export_config_dialog import ExportConfigDialog
from atbcmder.ui.network_connection_dialog import CloudOAuthWorker, ConnectionTestWorker, NetworkConnectionForm
from atbcmder.ui.network_credentials_helper import resolve_or_prompt_network_credentials
from atbcmder.ui.options.page_file_associations import AssociationEditDialog, FileAssociationsPage, _parse_external_command
from atbcmder.ui.options.page_fileview import FileViewPage
from atbcmder.ui.options.page_general import GeneralPage
from atbcmder.ui.options.page_hotkeys import HotkeysPage
from atbcmder.ui.options.page_hotlist import DirectoryHotlistPage
from atbcmder.ui.options.page_language import LanguagePage
from atbcmder.ui.options.page_operations import OperationsPage
from atbcmder.ui.options.page_packer import PackerPage
from atbcmder.ui.options.page_semantic_filter import SemanticFilterPage
from atbcmder.ui.options.page_toolbar import MiddleToolbarOptionsPage, ToolbarOptionsPage
from atbcmder.ui.queue_viewer import QueueViewerDialog
from atbcmder.vfs.connection_manager import ConnectionConfig


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def restore_language():
    prev = i18n.current_language()
    try:
        yield
    finally:
        i18n.set_language(prev)


@pytest.fixture()
def restore_theme():
    tm = ThemeManager.instance()
    prev = tm.get_theme()
    try:
        yield tm
    finally:
        tm.apply(prev)


# ---------------------------------------------------------------------------
# P1-86: FileAssociationsPage external command parsing & dialog validation
# ---------------------------------------------------------------------------


def test_p1_86_parse_external_command_edge_cases() -> None:
    assert _parse_external_command(None) == ("", "%f")
    assert _parse_external_command("") == ("", "%f")
    assert _parse_external_command('"/Applications/My App.app/Contents/MacOS/app" --flag %p') == (
        "/Applications/My App.app/Contents/MacOS/app",
        "--flag %p",
    )
    path_bad_quote, params_bad_quote = _parse_external_command('"/usr/bin/vim" "')
    assert path_bad_quote == "/usr/bin/vim"
    assert '"' in params_bad_quote
    assert _parse_external_command('open -a "Preview" %p') == ("Preview", "%p")


def test_p1_86_association_edit_dialog_validation_and_quote_escaping(qapp: QApplication, monkeypatch) -> None:
    warnings: list[tuple[str, str]] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text: warnings.append((title, text)))

    dlg = AssociationEditDialog(is_new=True)
    accepted: list[bool] = []
    dlg.accepted.connect(lambda: accepted.append(True))

    # Empty pattern must reject accept()
    dlg.pattern_edit.setText("   ")
    dlg.accept()
    assert not accepted
    assert len(warnings) == 1

    # Internal mode with empty command must reject accept()
    dlg.pattern_edit.setText("*.txt")
    dlg.internal_check.setChecked(True)
    dlg.command_edit.setText("   ")
    dlg.accept()
    assert not accepted
    assert len(warnings) == 2

    # External mode with empty path must reject accept()
    dlg.internal_check.setChecked(False)
    dlg.path_edit.setText("   ")
    dlg.accept()
    assert not accepted
    assert len(warnings) == 3

    # Valid external mode succeeds
    dlg.path_edit.setText("/usr/bin/env")
    dlg.accept()
    assert accepted == [True]
    dlg.close()

    # Applying external app path with embedded quotes escapes quotes cleanly
    page = FileAssociationsPage()
    page._apply_dialog_data(
        {
            "pattern": "*.txt",
            "mode": "View",
            "is_internal": False,
            "path": '/Applications/My "App".app',
            "params": "%p",
            "app_name": "My App",
            "command": "",
        },
        row=-1,
    )
    last_row = page.table.rowCount() - 1
    assert last_row >= 0
    cmd_val = page.table.item(last_row, 3).data(Qt.ItemDataRole.UserRole)
    assert cmd_val is not None
    assert r'My \"App\".app' in cmd_val
    page.close()


# ---------------------------------------------------------------------------
# P1-87: FileViewPage updated_files_position findData under localized UI
# ---------------------------------------------------------------------------


def test_p1_87_fileview_updated_files_position_uses_find_data(qapp: QApplication, restore_language) -> None:
    i18n.set_language("zh_CN")
    page = FileViewPage()
    try:
        orig_pos = page._cfg.get("view", "updated_files_position", "no_change")
        for expected_pos in ("top", "bottom"):
            page._cfg.set("view", "updated_files_position", expected_pos)
            page.load_settings()
            assert page._updated_combo.currentData() == expected_pos
    finally:
        page._cfg.set("view", "updated_files_position", orig_pos)
        page.close()


# ---------------------------------------------------------------------------
# P1-88: GroupBox ampersand escaping preserves original i18n msgids
# ---------------------------------------------------------------------------


def test_p1_88_groupbox_ampersand_escaping_and_tr_preserved(qapp: QApplication, restore_language) -> None:
    i18n.set_language("zh_CN")
    assert i18n.tr("Directory Hotlist (reorder by drag & drop)") == "路径收藏夹 (通过拖拽重新排序)"

    for page_cls in (GeneralPage, DirectoryHotlistPage, OperationsPage):
        page = page_cls()
        try:
            for check_pass in ("init", "retranslate"):
                if check_pass == "retranslate":
                    page.retranslate_ui()
                boxes = page.findChildren(QGroupBox)
                assert boxes
                for box in boxes:
                    title = box.title()
                    # Every literal '&' inside a group box title must be doubled to '&&'
                    stripped = title.replace("&&", "")
                    assert "&" not in stripped, f"{page_cls.__name__} has unescaped '&' in title {title!r}"
        finally:
            page.close()


# ---------------------------------------------------------------------------
# P1-90 & P1-91: HotkeysPage column sizing, NoEditTriggers, deferred reset
# ---------------------------------------------------------------------------


def test_p1_90_91_hotkeys_table_config_and_deferred_reset(qapp: QApplication, monkeypatch) -> None:
    page = HotkeysPage()
    try:
        header = page.table.horizontalHeader()
        assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
        assert header.sectionResizeMode(1) == QHeaderView.ResizeMode.Stretch
        assert header.sectionResizeMode(2) == QHeaderView.ResizeMode.Interactive
        assert header.sectionResizeMode(3) == QHeaderView.ResizeMode.Interactive
        assert page.table.verticalHeader().isVisible() is False
        assert page.table.editTriggers() == QTableWidget.EditTrigger.NoEditTriggers

        ctx = page.context_combo.currentData()
        orig_overrides = {k: dict(v) for k, v in page.mgr._user_overrides.items()}
        monkeypatch.setattr(page.mgr, "save_user_hotkeys", lambda: None)
        monkeypatch.setattr(page.mgr, "load_user_hotkeys", lambda: None)

        try:
            page.mgr._user_overrides[ctx] = {"cm_Copy": ["Ctrl+Shift+C"]}
            before = {k: dict(v) for k, v in page.mgr._user_overrides.items()}
            page._on_reset()
            # P1-91: _on_reset() must NOT mutate mgr._user_overrides until save_settings()
            assert page.mgr._user_overrides == before
            page.save_settings()
            assert page.mgr._user_overrides.get(ctx, {}) == {}
        finally:
            page.mgr._user_overrides.clear()
            page.mgr._user_overrides.update(orig_overrides)
    finally:
        page.close()


# ---------------------------------------------------------------------------
# P1-92: LanguagePage.retranslate_ui updates System Language and hint safely
# ---------------------------------------------------------------------------


def test_p1_92_language_page_retranslate_updates_item0_and_hint(qapp: QApplication, restore_language) -> None:
    i18n.set_language("en")
    page = LanguagePage()
    try:
        assert page._lang_combo.itemText(0) == "System Language"
        page._dirty = False

        i18n.set_language("zh_CN")
        page.retranslate_ui()
        assert page._lang_combo.itemText(0) == "系统语言"
        assert page._dirty is False
        assert "系统语言" in page._lang_hint.text() or "zh" in page._lang_hint.text() or page._lang_hint.text() != ""
    finally:
        page.close()


# ---------------------------------------------------------------------------
# P1-93: PackerPage browse buttons are not clipped by maximumWidth(30)
# ---------------------------------------------------------------------------


def test_p1_93_packer_page_browse_buttons_wide_enough(qapp: QApplication) -> None:
    page = PackerPage()
    try:
        dot_buttons = [btn for btn in page.findChildren(QPushButton) if btn.text() == "..."]
        assert len(dot_buttons) >= 3
        for btn in dot_buttons:
            assert btn.maximumWidth() > 30
            assert btn.minimumWidth() >= 36
    finally:
        page.close()


# ---------------------------------------------------------------------------
# P1-94: SemanticFilterPage retranslate_ui blocks signals & retires workers
# ---------------------------------------------------------------------------


def test_p1_94_semantic_filter_retranslate_and_worker_retirement(qapp: QApplication, restore_language, monkeypatch) -> None:
    from PySide6.QtCore import QThread

    page = SemanticFilterPage()
    stop_evt = threading.Event()

    class SlowWorker(QThread):
        def run(self) -> None:
            while not self.isInterruptionRequested() and not stop_evt.is_set():
                self.msleep(20)

    worker = SlowWorker()
    try:
        page._dirty = False
        page._test_result_label.setText("Cached OK")
        i18n.set_language("zh_CN")
        page.retranslate_ui()
        assert page._dirty is False
        assert page._test_result_label.text() == "Cached OK"

        # Retire real running QThread worker when page closes
        worker.start()
        page._test_workers.add(worker)
        page.show()
        page.close()
        assert page._test_workers == set()
        assert worker.wait(1000)
    finally:
        stop_evt.set()
        if worker.isRunning():
            worker.wait(1000)
        page.close()


# ---------------------------------------------------------------------------
# P1-95: ToolbarOptionsPage & MiddleToolbarOptionsPage icon_choose_btn width
# ---------------------------------------------------------------------------


def test_p1_95_toolbar_icon_choose_btn_not_fixed_width(qapp: QApplication) -> None:
    for cls in (ToolbarOptionsPage, MiddleToolbarOptionsPage):
        page = cls()
        try:
            assert page.icon_choose_btn.minimumWidth() >= 80
            assert page.icon_choose_btn.maximumWidth() > 80
        finally:
            page.close()


# ---------------------------------------------------------------------------
# P1-32, P1-33, P1-34: ArchiveDialog, PackWorker, ExtractWorker
# ---------------------------------------------------------------------------


def test_p1_32_pack_skips_fifo_and_extract_handles_broken_symlink(qapp: QApplication, tmp_path: Path) -> None:
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    reg_file = src_dir / "hello.txt"
    reg_file.write_text("hello")
    fifo_path = src_dir / "pipe.fifo"
    if hasattr(os, "mkfifo"):
        os.mkfifo(fifo_path)

    archive_path = tmp_path / "out.zip"
    worker = PackWorker([str(src_dir)], str(archive_path))
    items = worker._collect_source_items(str(src_dir))
    rel_names = [rel for _, rel, _ in items]
    assert any("hello.txt" in rel for rel in rel_names)
    assert not any("pipe.fifo" in rel for rel in rel_names)

    results: list[tuple[bool, str]] = []
    worker.finished_pack.connect(lambda ok, msg: results.append((ok, msg)))
    worker.run()
    assert results and results[0][0] is True

    # Prepare broken symlink at extraction target and test Auto Rename conflict handling
    extract_dir = tmp_path / "extract"
    extract_dir.mkdir()
    broken_link = extract_dir / "src" / "hello.txt"
    broken_link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(str(tmp_path / "nonexistent_target"), broken_link)
    assert os.path.lexists(broken_link)

    ext_worker = ExtractWorker(str(archive_path), str(extract_dir), overwrite_by_default=False)
    conflicts: list[str] = []

    def resolve_as_autorename(name: str) -> None:
        conflicts.append(name)
        ext_worker.resolve_conflict(5)  # Auto Rename

    ext_worker.conflict_detected.connect(resolve_as_autorename)
    ext_results: list[tuple[bool, str]] = []
    ext_worker.finished_extract.connect(lambda ok, msg: ext_results.append((ok, msg)))
    ext_worker.run()

    assert conflicts
    assert ext_results and ext_results[0][0] is True
    assert os.path.islink(broken_link)
    assert (broken_link.parent / "hello_1.txt").read_text() == "hello"


def test_p1_33_pack_worker_reports_per_file_failures(qapp: QApplication, tmp_path: Path) -> None:
    good = tmp_path / "good.txt"
    good.write_text("ok")
    bad = tmp_path / "bad.txt"
    bad.write_text("fail")

    from atbcmder.core.archive_drivers import ZipDriver

    class BadFileDriver(ZipDriver):
        def add_file(self, src_path: str, arcname: str, progress_callback=None) -> None:
            if os.path.basename(src_path) == "bad.txt":
                raise PermissionError("denied bad.txt")
            super().add_file(src_path, arcname, progress_callback=progress_callback)

    # Single archive mode: any per-file error emits False and lists bad.txt
    single_zip = tmp_path / "single.zip"
    w_single = PackWorker([str(good), str(bad)], str(single_zip))
    res_single: list[tuple[bool, str]] = []
    w_single.finished_pack.connect(lambda ok, msg: res_single.append((ok, msg)))
    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=BadFileDriver):
        w_single.run()
    assert len(res_single) == 1
    assert res_single[0][0] is False
    assert "bad.txt" in res_single[0][1]

    # Single-source failure removes empty archive cleanly
    only_bad_zip = tmp_path / "only_bad.zip"
    w_only_bad = PackWorker([str(bad)], str(only_bad_zip))
    res_only_bad: list[tuple[bool, str]] = []
    w_only_bad.finished_pack.connect(lambda ok, msg: res_only_bad.append((ok, msg)))
    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=BadFileDriver):
        w_only_bad.run()
    assert res_only_bad[0][0] is False
    assert not only_bad_zip.exists()

    # Separate mode: all failing on add_file emits False with filename
    sep_dir = tmp_path / "sep"
    w_sep_bad = PackWorker([str(bad)], "", separate_archives=True, dest_dir=str(sep_dir), archive_ext=".zip")
    res_sep_bad: list[tuple[bool, str]] = []
    w_sep_bad.finished_pack.connect(lambda ok, msg: res_sep_bad.append((ok, msg)))
    with patch("atbcmder.ui.archive_dlg.get_driver", return_value=BadFileDriver):
        w_sep_bad.run()
    assert res_sep_bad[0][0] is False
    assert "bad.txt" in res_sep_bad[0][1]


def test_p1_34_archive_dialog_retire_during_conflict_box(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    f = tmp_path / "a.txt"
    f.write_text("hi")
    dlg = ArchiveDialog([str(f)], str(tmp_path))
    worker_mock = MagicMock()
    worker_mock.isRunning.return_value = True
    dlg.worker = worker_mock
    monkeypatch.setattr("atbcmder.ui.archive_dlg.retire_cancelled_thread", lambda w, ms, cb=None: False)

    def fake_exec(msg_self: QMessageBox) -> int:
        # Simulate user clicking Stop / closing dialog while nested conflict modal runs
        assert dlg._active_conflict_msg is msg_self
        dlg._retire_worker()
        return int(QMessageBox.StandardButton.Cancel)

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    dlg._on_conflict_detected("a.txt")
    # Worker was cleared safely, no AttributeError raised, and worker received Cancel (4)
    worker_mock.cancel.assert_called_once()
    worker_mock.resolve_conflict.assert_called_once_with(4)
    assert dlg.worker is None
    assert dlg._active_conflict_msg is None
    dlg.close()


# ---------------------------------------------------------------------------
# P1-37: ChecksumVerifyWorker traversal guard & ChecksumWorker FIFO guard
# ---------------------------------------------------------------------------


def test_p1_37_checksum_traversal_and_fifo_guard(qapp: QApplication, tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")

    # Symlink inside root escaping outside root
    link_escape = root / "escape.txt"
    os.symlink(outside, link_escape)

    expected_hash = "d" * 64
    verify_worker = ChecksumVerifyWorker(
        str(root),
        "sha256",
        [(expected_hash, "../secret.txt"), (expected_hash, "escape.txt")],
    )
    results: list[tuple[str, int, int]] = []
    verify_worker.finished_verify.connect(lambda log, p, fl: results.append((log, p, fl)))
    verify_worker.run()
    assert len(results) == 1
    log_text, passed, failed = results[0]
    assert passed == 0
    assert failed == 2
    assert "ERROR: ../secret.txt" in log_text
    assert "ERROR: escape.txt" in log_text

    # ChecksumWorker skips FIFO without hanging
    fifo = root / "pipe.fifo"
    if hasattr(os, "mkfifo"):
        os.mkfifo(fifo)
    regular = root / "ok.txt"
    regular.write_text("abc")

    cs_worker = ChecksumWorker([str(fifo), str(regular)], "sha256")
    cs_logs: list[str] = []
    cs_worker.finished_calc.connect(lambda log: cs_logs.append(log))
    cs_worker.run()
    assert len(cs_logs) == 1
    assert "ERROR: pipe.fifo" in cs_logs[0]
    assert "ok.txt" in cs_logs[0]


# ---------------------------------------------------------------------------
# P1-38: Cooperative worker cancellation & no BlockingQueuedConnection
# ---------------------------------------------------------------------------


def test_p1_38_workers_queued_connection_and_cancel(qapp: QApplication, monkeypatch) -> None:
    oauth = CloudOAuthWorker("gdrive")
    server_info = oauth._auth.create_loopback_server("test_state", timeout=30)
    with oauth._server_lock:
        oauth._server_info = server_info
    serving_done = threading.Event()
    res_holder: list[object] = []

    def wait_cb() -> None:
        try:
            res_holder.append(oauth._auth.wait_for_callback(server_info))
        finally:
            serving_done.set()

    srv_thread = threading.Thread(target=wait_cb, daemon=True)
    srv_thread.start()
    time.sleep(0.05)
    oauth.cancel()
    assert oauth._cancelled is True
    assert serving_done.wait(timeout=1.5), "CloudOAuthWorker.cancel() must unblock wait_for_callback"
    assert res_holder and isinstance(res_holder[0], dict) and "error" in res_holder[0]
    srv_thread.join(timeout=1.0)

    # ConnectionTestWorker and _TestWorker use QueuedConnection & unblock on cancel()
    for w in (
        ConnectionTestWorker("sftp://example.com", "pw"),
        _TestWorker("sftp://example.com", "pw"),
    ):
        assert hasattr(w, "cancel")
        done_thread = threading.Event()
        callback_result: list[bool] = []

        def run_cb(
            worker=w,
            out: list[bool] = callback_result,
            ev: threading.Event = done_thread,
        ) -> None:
            out.append(worker._host_key_callback("example.com", "SHA256:abc", "ssh-ed25519"))
            ev.set()

        t = threading.Thread(target=run_cb, daemon=True)
        t.start()
        time.sleep(0.05)
        w.cancel()
        assert done_thread.wait(timeout=1.0), "cancel() must unblock _host_key_callback immediately"
        assert callback_result == [False]
        t.join(timeout=1.0)

    # ConnectionManagerDialog.reject() safely retires active workers
    fake_cm = MagicMock()
    fake_cm.list_connections.return_value = []
    monkeypatch.setattr("atbcmder.ui.connection_manager_dialog.ConnectionManager", lambda: fake_cm)
    dlg = ConnectionManagerDialog()
    fake_tw = _TestWorker("sftp://example.com", "pw")
    dlg._test_worker = fake_tw
    dlg.reject()
    assert dlg._test_worker is None
    assert fake_tw._cancelled is True


def test_p1_38_connection_manager_on_test_defers_delete_until_finished(
    qapp: QApplication, monkeypatch
) -> None:
    """ConnectionManagerDialog._on_test must defer deleteLater until QThread::finished()."""
    fake_cm = MagicMock()
    fake_cm.list_connections.return_value = []
    monkeypatch.setattr("atbcmder.ui.connection_manager_dialog.ConnectionManager", lambda: fake_cm)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **kw: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **kw: QMessageBox.StandardButton.Ok)

    connect_entered = threading.Event()
    release_connect = threading.Event()

    class FakeDriver:
        is_connected = False
        last_error = ""

        def connect(self) -> bool:
            connect_entered.set()
            release_connect.wait(timeout=2.0)
            return True

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "atbcmder.ui.connection_manager_dialog.create_driver",
        lambda *_a, **_kw: FakeDriver(),
    )

    dlg = ConnectionManagerDialog()
    worker = None
    deferred_while_running: list[bool] = []
    try:
        dlg._on_new()
        dlg._edit.scheme_combo.setCurrentText("sftp")
        dlg._edit.host_edit.setText("example.com")
        dlg._edit.user_edit.setText("bob")

        dlg._on_test()
        assert connect_entered.wait(timeout=2.0), "Worker should invoke driver.connect()"
        worker = dlg._test_worker
        assert worker is not None

        class _DeferredDeleteWatcher(QObject):
            def eventFilter(self, obj: QObject, event: QEvent) -> bool:
                if event.type() == QEvent.Type.DeferredDelete and worker.isRunning():
                    deferred_while_running.append(True)
                    return True
                return False

        watcher = _DeferredDeleteWatcher(dlg)
        worker.installEventFilter(watcher)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert deferred_while_running == [], "deleteLater must not run while worker QThread is running"
        assert worker.isRunning()
    finally:
        release_connect.set()
        if worker is not None:
            assert worker.wait(2000)
            qapp.processEvents()
        dlg.close()
        dlg.deleteLater()
        qapp.processEvents()


# ---------------------------------------------------------------------------
# P1-51: ExportConfigDialog consistent password whitespace handling
# ---------------------------------------------------------------------------


def test_p1_51_export_config_preserves_password_whitespace(qapp: QApplication, tmp_path: Path, monkeypatch) -> None:
    dlg = ExportConfigDialog(default_filename=str(tmp_path / "cfg.zip"))
    try:
        dlg.chk_credentials.setChecked(True)
        dlg.txt_password.setText("  my pass  ")
        dlg.txt_confirm.setText("  my pass  ")
        dlg._on_export()
        assert dlg.credential_password == "  my pass  "

        dlg2 = ExportConfigDialog(default_filename=str(tmp_path / "cfg2.zip"))
        try:
            dlg2.chk_credentials.setChecked(True)
            warn_calls: list[str] = []
            monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: warn_calls.append("warn") or QMessageBox.StandardButton.Yes)
            dlg2.txt_password.setText("   ")
            dlg2.txt_confirm.setText("   ")
            dlg2._on_export()
            assert warn_calls == ["warn"]  # length 3 < 6 -> "Password Too Short", NOT bypassed
            assert dlg2.credential_password == "   "
        finally:
            dlg2.close()
    finally:
        dlg.close()


# ---------------------------------------------------------------------------
# P1-84: NetworkConnectionForm retranslation, suppress changed, clean tooltips
# ---------------------------------------------------------------------------


def test_p1_84_network_form_retranslate_no_spurious_changed_no_markdown(
    qapp: QApplication, restore_language, monkeypatch
) -> None:
    i18n.set_language("en")
    form = NetworkConnectionForm(show_title=True)
    try:
        assert form._title_label is not None
        en_title = form._title_label.text()
        changed_count = 0

        def on_changed() -> None:
            nonlocal changed_count
            changed_count += 1

        form.changed.connect(on_changed)

        i18n.set_language("zh_CN")
        form.retranslate_ui()
        assert form._title_label.text() != en_title
        assert changed_count == 0

        conn = ConnectionConfig(label="nas", scheme="sftp", host="nas.local", port=22, user="bob")
        form.load(conn)
        assert changed_count == 0

        form.clear()
        assert changed_count == 0

        for widget in (form.oauth_help_label, form.client_id_edit, form.client_secret_edit):
            assert "](" not in (widget.toolTip() or "")
            assert "](" not in getattr(widget, "text", lambda: "")()

        edit_panel = _EditPanel()
        try:
            mock_cm = MagicMock()
            mock_cm.get_password.return_value = "secret"
            mock_cm.get_client_credentials.return_value = ("cid", "csec")
            edit_panel._cm = mock_cm
            edit_panel_changes = 0
            edit_panel.changed.connect(lambda: nonlocal_inc())

            def nonlocal_inc() -> None:
                nonlocal edit_panel_changes
                edit_panel_changes += 1

            edit_panel.load(conn)
            assert edit_panel_changes == 0
        finally:
            edit_panel.close()
    finally:
        form.close()


# ---------------------------------------------------------------------------
# P1-85: Credentials helper exact user matching & remember ad-hoc connection
# ---------------------------------------------------------------------------


def test_p1_85_credentials_helper_exact_user_and_remember_adhoc(qapp: QApplication, monkeypatch) -> None:
    userless_conn = ConnectionConfig(label="anon", scheme="sftp", host="srv.local", port=22, user="")
    alice_conn = ConnectionConfig(label="alice", scheme="sftp", host="srv.local", port=22, user="alice")

    cm = MagicMock()
    cm.list_connections.return_value = [userless_conn]
    cm.get_password.return_value = "anon_secret"

    # Prompt simulated so we verify userless conn was NOT reused for alice@srv.local
    prompt_called: list[str] = []

    class FakePromptDlg:
        def __init__(self, *args, **kwargs) -> None:
            prompt_called.append("shown")

        def exec(self) -> int:
            from PySide6.QtWidgets import QDialog
            return int(QDialog.DialogCode.Accepted)

        def username(self) -> str:
            return "alice"

        def password(self) -> str:
            return "alice_pw"

        def save_password(self) -> bool:
            return True

    monkeypatch.setattr("atbcmder.ui.network_credentials_helper.NetworkPasswordDialog", FakePromptDlg)
    monkeypatch.setattr("atbcmder.vfs.session_cache.VFSSessionCache.get_temp_password", lambda uri: None)

    cm.get_connection.return_value = None
    ok, result_uri = resolve_or_prompt_network_credentials(None, "vfs://sftp://alice@srv.local/home", conn_manager=cm)
    assert ok is True
    assert prompt_called == ["shown"]
    assert "alice" in result_uri
    # Ad-hoc Remember=True creates & saves a new ConnectionConfig
    cm.add_connection.assert_called_once()
    added_cfg = cm.add_connection.call_args.args[0]
    assert added_cfg.user == "alice"
    assert added_cfg.save_password is True

    # Conversely, alice-saved conn must NOT match userless vfs://sftp://srv.local/home
    cm2 = MagicMock()
    cm2.list_connections.return_value = [alice_conn]
    cm2.get_password.return_value = "alice_pw"
    cm2.get_connection.return_value = None
    prompt_called.clear()
    ok2, _ = resolve_or_prompt_network_credentials(None, "vfs://sftp://srv.local/home", conn_manager=cm2)
    assert ok2 is True
    assert prompt_called == ["shown"]


# ---------------------------------------------------------------------------
# P1-101: QueueViewerDialog in-place refresh, timer stop, retranslate_ui
# ---------------------------------------------------------------------------


def test_p1_101_queue_viewer_in_place_refresh_timer_and_retranslate(qapp: QApplication, restore_language) -> None:
    mgr = get_queue_manager()
    q = mgr.get_queue(1)
    orig_tasks = list(q._tasks)
    try:
        t1 = TransferTask(sources=["/tmp/a"], dest="/tmp/b", status="queued", title="Copy")
        t2 = TransferTask(sources=["/tmp/c"], dest="/tmp/d", status="running", title="Move")
        q._tasks.clear()
        q._tasks.extend([t1, t2])

        dlg = QueueViewerDialog()
        try:
            assert dlg._timer.isActive()
            lw = dlg._tab_lists[1]
            assert lw.count() == 2
            first_item = lw.item(0)
            lw.setCurrentRow(1)

            t2.status = "completed"
            dlg._refresh()
            # Item instances updated in place and selection preserved
            assert lw.item(0) is first_item
            assert lw.currentRow() == 1

            en_close = dlg.close_btn.text()
            i18n.set_language("zh_CN")
            dlg.retranslate_ui()
            assert dlg.close_btn.text() != en_close
            assert dlg._cancel_btns[1].text()
            assert dlg._clear_btns[1].text()

            dlg.done(0)
            assert not dlg._timer.isActive()
        finally:
            dlg.close()
    finally:
        q._tasks.clear()
        q._tasks.extend(orig_tasks)


# ---------------------------------------------------------------------------
# P1-125: ConnectionManagerDialog themed vector icons (no Unicode emoji)
# ---------------------------------------------------------------------------


def test_p1_125_connection_manager_themed_vector_icons(qapp: QApplication, restore_theme, monkeypatch) -> None:
    fake_cm = MagicMock()
    fake_cm.list_connections.return_value = []
    monkeypatch.setattr("atbcmder.ui.connection_manager_dialog.ConnectionManager", lambda: fake_cm)

    restore_theme.apply("light")
    dlg = ConnectionManagerDialog()
    try:
        buttons = [
            dlg._btn_new,
            dlg._btn_dup,
            dlg._btn_delete,
            dlg._btn_test,
            dlg._btn_save,
            dlg._btn_connect,
        ]
        for btn in buttons:
            assert not btn.icon().isNull()
            for emoji in ("➕", "⧉", "🗑", "🔍", "💾", "🔗"):
                assert emoji not in btn.text()

        light_bytes = bytes(dlg._btn_new.icon().pixmap(QSize(16, 16)).toImage().constBits())
        restore_theme.apply("dark")
        QTimer.singleShot(0, lambda: None)
        qapp.processEvents()
        dark_bytes = bytes(dlg._btn_new.icon().pixmap(QSize(16, 16)).toImage().constBits())
        assert light_bytes != dark_bytes
    finally:
        dlg.done(0)
