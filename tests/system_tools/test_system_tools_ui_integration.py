"""Review reproductions for preserving user choices and result evidence."""
from __future__ import annotations

import json
from pathlib import Path
import plistlib
import subprocess

from PySide6.QtCore import Qt

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import AppInfo, AppRemnant, CleanCategory, CleanResult, UninstallPreview
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel
from tests._platform import macos_only


def test_retranslate_keeps_explicitly_deselected_cleanup_category(qapp, tmp_path: Path) -> None:
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    panel.load_scan_results([
        CleanCategory(id="trash", name="Trash", risk="safe", size_bytes=4096, paths=[str(tmp_path / ".Trash/retained")]),
    ])
    panel.category_table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert panel.get_selected_clean_paths() == []
    panel.retranslate_ui()
    assert panel.get_selected_clean_paths() == []
    panel.deleteLater()


def test_clean_result_keeps_per_path_outcomes_and_estimate_kind() -> None:
    raw = {
        "type": "clean_done", "freed_bytes": 8192, "errors": ["second: access denied"],
        "completed_paths": ["/fixture/first"], "failed_paths": ["/fixture/second"],
        "skipped_paths": ["/fixture/third"], "status": "partial", "bytes_kind": "allocated_removed_estimate",
    }
    retained = CleanResult.from_json(raw).to_dict()
    assert retained.get("completed_paths") == ["/fixture/first"]
    assert retained.get("failed_paths") == ["/fixture/second"]
    assert retained.get("skipped_paths") == ["/fixture/third"]
    assert retained.get("status") == "partial"
    assert retained.get("bytes_kind") == "allocated_removed_estimate"


@macos_only("uninstalls a .app from /Applications")
def test_sandbox_trash_rejects_application_replaced_since_preview(qapp, bridge_binary: Path, tmp_path: Path, monkeypatch) -> None:
    app = tmp_path / "Applications/Audit.app"
    (app / "Contents").mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({"CFBundleName": "Audit", "CFBundleIdentifier": "org.audit.review"}))
    process = subprocess.run([str(bridge_binary), "uninstall", "--dry-run", str(app), "--home", str(tmp_path)], capture_output=True, text=True, check=True)
    preview = UninstallPreview.from_json(json.loads(process.stdout))
    app.rename(app.with_name("Audit-reviewed.app"))
    (app / "Contents").mkdir(parents=True)
    keep = app / "Contents/replacement-data"
    keep.write_text("new application identity must survive", encoding="utf-8")
    panel = UninstallPanel()
    panel._selected_app = preview.app
    panel.display_preview(preview)
    monkeypatch.setattr("atbcmder.ui.system_tools.uninstall_panel.is_sandboxed", lambda: True)
    monkeypatch.setattr("atbcmder.ui.system_tools.uninstall_panel.send_to_trash", lambda path: Path(path).rename(tmp_path / "Trash-moved.app"))
    monkeypatch.setattr(AtbSysBridge.instance(), "run_uninstall_execute", lambda *args, **kwargs: False)
    panel._execute_uninstall(remnants_only=False)
    assert keep.exists(), "native Trash must validate the reviewed app identity before moving it"
    panel.deleteLater()


def test_safe_category_explicit_default_keep_is_respected(qapp, tmp_path: Path) -> None:
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    panel.load_scan_results([CleanCategory(id="persistent", name="Retain", risk="safe", selected=False, size_bytes=100, paths=[str(tmp_path / "keep")])])
    assert panel.get_selected_clean_paths() == []
    panel.deleteLater()


def test_cleanup_audit_records_actual_paths_instead_of_unselected_categories(qapp, tmp_path: Path, monkeypatch) -> None:
    log = tmp_path / "operations.log"
    monkeypatch.setattr("atbcmder.core.atbsys.audit.get_operations_log_path", lambda: log)
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    panel.load_scan_results([CleanCategory(id="unselected", name="Unselected Secret", size_bytes=4000, paths=[str(tmp_path / "unselected")], selected=False)])
    result = CleanResult.from_json({"type": "clean_done", "freed_bytes": 4096, "errors": ["failed: denied"], "completed_paths": [str(tmp_path / "completed")], "failed_paths": [str(tmp_path / "failed")], "status": "partial", "bytes_kind": "allocated_removed_estimate"})
    panel._on_clean_result(result)
    content = log.read_text(encoding="utf-8")
    assert str(tmp_path / "completed") in content
    assert str(tmp_path / "failed") in content
    assert "Unselected Secret" not in content
    assert str(tmp_path / "unselected") not in content
    panel.deleteLater()


def test_cleanup_confirmation_uses_whitelist_filtered_path_estimates(qapp, tmp_path: Path, monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    first, kept = str(tmp_path / "first"), str(tmp_path / "kept")
    panel.load_scan_results([CleanCategory(id="caches", name="Cache", risk="safe", size_bytes=4096, paths=[first, kept], path_bytes={first: 1024, kept: 3072})])
    panel.set_whitelist([kept])
    messages: list[str] = []
    def reject(parent, title, message, *args):
        messages.append(message)
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question", reject)
    panel._on_execute_clicked()
    assert len(messages) == 1
    assert "1.0 KB" in messages[0]
    assert "4.0 KB" not in messages[0]
    panel.deleteLater()


def test_only_kept_remnants_cannot_enable_deletion(qapp) -> None:
    panel = UninstallPanel()
    panel.display_preview(UninstallPreview(app=AppInfo(name="Audit"), plan_id="fixture", remnants=[AppRemnant(path="/fixture/personal", selected=False)]))
    assert not panel.remnants_only_button.isEnabled()
    panel._on_bridge_error("fixture")
    assert not panel.remnants_only_button.isEnabled()
    panel.deleteLater()


def test_remnant_completion_preserves_kept_rows_and_footprint(qapp, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("atbcmder.core.atbsys.audit.get_operations_log_path", lambda: tmp_path / "audit.log")
    panel = UninstallPanel()
    kept = AppRemnant(path="/fixture/personal", size_bytes=300, selected=False)
    panel.display_preview(UninstallPreview(app=AppInfo(name="Audit", size_bytes=100), plan_id="fixture", remnants=[AppRemnant(path="/fixture/cache", size_bytes=200, selected=True), kept], total_bytes=600))
    panel._is_remnants_only = True
    panel._on_uninstall_completed("Audit", 200, success=True)
    assert panel._current_preview.remnants == [kept]
    assert panel._current_preview.total_bytes == 400
    assert panel.remnants_table.rowCount() == 1
    assert panel.remnants_table.item(0, 0).text() == kept.path
    assert not panel.remnants_only_button.isEnabled()
    panel.deleteLater()
