"""Regression tests for issue #201: small correctness fixes from the 2026-11-13 audit."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QMessageBox

from atbcmder.core.atbsys.schemas import AppInfo, AppRemnant, UninstallPreview
from atbcmder.plugins.dsx.source_ast import SourceASTPlugin
from atbcmder.ui.multi_rename import MultiRenameDialog
from atbcmder.ui.system_tools import uninstall_panel as up

REPO_ROOT = Path(__file__).resolve().parents[3]


# --- source_ast ---------------------------------------------------------------


def test_source_ast_syntax_error_logs_warning_and_yields_nothing(tmp_path, caplog):
    bad = tmp_path / "broken.py"
    bad.write_text("def broken(:\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        result = list(SourceASTPlugin().extract_content(str(bad)))
    assert result == []
    assert str(bad) in caplog.text


def test_source_ast_unreadable_file_logs_warning_and_yields_nothing(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        result = list(SourceASTPlugin().extract_content(str(tmp_path / "missing.py")))
    assert result == []
    assert "missing.py" in caplog.text


# --- multi-rename range tags ----------------------------------------------------


def _preview(qapp, paths: list[str], name_mask: str, ext_mask: str) -> list[str]:
    dlg = MultiRenameDialog(paths)
    dlg.name_mask.setText(name_mask)
    dlg.ext_mask.setText(ext_mask)
    dlg._preview_rename()
    return [dlg.table.item(i, 1).text() for i in range(len(paths))]


def test_extension_range_tag_when_extension_equals_name(qapp, tmp_path):
    f = tmp_path / "txt.txt"
    f.write_text("x")
    assert _preview(qapp, [str(f)], "[N]", "[E1-2]") == ["txt.tx"]


def test_name_range_tag_in_extension_template(qapp, tmp_path):
    f = tmp_path / "report.md"
    f.write_text("x")
    assert _preview(qapp, [str(f)], "[N1-3]", "[N4-]") == ["rep.ort"]


def test_extension_range_tag_in_name_template(qapp, tmp_path):
    f = tmp_path / "photo.jpeg"
    f.write_text("x")
    assert _preview(qapp, [str(f)], "[N]_[E1-3]", "[E]") == ["photo_jpe.jpeg"]


def test_empty_extension_range_tag_expands_to_empty(qapp, tmp_path):
    f = tmp_path / "README"
    f.write_text("x")
    assert _preview(qapp, [str(f)], "[N1-3][E1-2]", "[E]") == ["REA"]


# --- uninstall partial success --------------------------------------------------


@pytest.fixture
def sandboxed_panel(qapp, tmp_path):
    bundle = tmp_path / "Target.app"
    bundle.mkdir()
    panel = up.UninstallPanel()
    app = AppInfo(name="Target", bundle_id="com.target.app", version="1.0", size_bytes=5000, path=str(bundle))
    remnant = AppRemnant(path=str(tmp_path / "cache"), size_bytes=100, category="Caches", selected=True)
    preview = UninstallPreview(plan_id="fixture", app=app, remnants=[remnant], total_bytes=5100)
    panel.display_preview(preview)
    with patch.object(up, "is_sandboxed", return_value=True), \
         patch.object(up, "_reviewed_app_is_current", return_value=True), \
         patch.object(up, "send_to_trash") as trash, \
         patch("atbcmder.core.atbsys.audit.log_uninstall_operation") as audit, \
         patch.object(QMessageBox, "warning") as warn:
        yield panel, preview, trash, audit, warn


def _assert_partial(panel, preview, audit, warn, *, can_retry: bool) -> None:
    assert panel._is_uninstalling is False
    assert panel._app_trashed is False
    assert panel._current_preview is preview
    assert (preview.plan_id == "fixture") is can_retry
    assert panel.remnants_only_button.isEnabled() is can_retry
    assert not panel.delete_button.isEnabled()
    assert panel.refresh_button.isEnabled()
    assert "Trash" in panel.step_label.text()
    assert "encountered an error" not in panel.step_label.text()
    warn.assert_called_once()
    assert "Partially" in warn.call_args.args[1]
    audit.assert_called_once()
    assert audit.call_args.kwargs["success"] is False


def _wait_trash(panel) -> None:
    if getattr(panel, "_trash_worker", None) is not None:
        assert panel._trash_worker.wait(5000)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()


def test_trashed_app_with_remnant_cleanup_start_failure_is_partial(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=False):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    trash.assert_called_once()
    _assert_partial(panel, preview, audit, warn, can_retry=True)


def test_trashed_app_with_remnant_cleanup_error_is_partial(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    assert panel._is_uninstalling is True
    panel._on_uninstall_completed("Target", 0, success=False)
    # The bridge consumed the single-use plan, so a retry needs a fresh scan.
    _assert_partial(panel, preview, audit, warn, can_retry=False)
    assert "Scan again" in panel.step_label.text()


def test_trashed_app_with_remnant_cleanup_bridge_error_is_partial(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    panel._on_bridge_error("atbsys uninstall crashed")
    _assert_partial(panel, preview, audit, warn, can_retry=False)


def test_sync_bridge_error_during_start_is_reported_once(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel

    def fail_start(*_args, **_kwargs):
        panel._on_bridge_error("atbsys uninstall failed to start.")
        return False

    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", side_effect=fail_start):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    _assert_partial(panel, preview, audit, warn, can_retry=True)


def test_trashed_app_with_successful_remnant_cleanup_is_full_success(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    panel._on_uninstall_completed("Target", 5100, success=True)
    warn.assert_not_called()
    assert panel.detail_name_label.text() == "Uninstalled Target"
    assert audit.call_args.kwargs["success"] is True


def test_remnants_retry_after_partial_success_targets_remnants_only(sandboxed_panel):
    panel, preview, trash, audit, warn = sandboxed_panel
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=False):
        panel._execute_uninstall(remnants_only=False)
        _wait_trash(panel)
    with patch("atbcmder.core.atbsys.bridge.AtbSysBridge.run_uninstall_execute", return_value=True) as run, \
         patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
        panel.remnants_only_button.click()
    assert run.call_args.kwargs["remnants_only"] is True
    assert trash.call_count == 1


# --- duplicate definitions --------------------------------------------------------


def test_no_duplicate_definitions_or_dict_keys():
    proc = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--select", "F811,F601", "--output-format", "concise", "src"],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if "No module named ruff" in proc.stderr:
        pytest.skip("ruff not installed")
    assert proc.returncode == 0, proc.stdout


def test_tag_like_text_in_original_name_is_not_reexpanded(qapp, tmp_path):
    f = tmp_path / "a[E1][N].txt"
    f.write_text("x")
    assert _preview(qapp, [str(f)], "[N]", "[E]") == ["a[E1][N].txt"]
