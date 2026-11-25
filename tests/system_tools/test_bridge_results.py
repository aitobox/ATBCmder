"""Verify UI-facing safety state survives the JSON protocol."""

import json
from pathlib import Path
from types import SimpleNamespace

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import AnalyzeTree, UninstallPreview
from atbcmder.ui.system_tools.clean_panel import CleanPanel


def test_clean_errors_are_not_reported_as_success(qapp) -> None:
    bridge = AtbSysBridge()
    completed: list[int] = []
    errors: list[str] = []
    bridge.clean_completed.connect(completed.append)
    bridge.error_occurred.connect(errors.append)
    bridge._handle_clean_progress_line(json.dumps({
        "type": "clean_done", "freed_bytes": 12, "errors": ["fixture: permission denied"],
    }))
    assert completed == []
    assert errors and "permission denied" in errors[0]


def test_incomplete_clean_status_without_errors_cannot_emit_success(qapp) -> None:
    bridge = AtbSysBridge()
    completed, errors = [], []
    bridge.clean_completed.connect(completed.append)
    bridge.error_occurred.connect(errors.append)
    bridge._handle_clean_progress_line(json.dumps({"type": "clean_done", "status": "partial", "errors": []}))
    assert completed == []
    assert errors


def test_legacy_scan_cannot_authorize_unreviewed_execution(qapp) -> None:
    bridge = AtbSysBridge(binary_path="/usr/bin/true")
    assert bridge.run_clean_execute(["/fixture/cache"]) is False
    assert bridge.run_uninstall_execute("org.fixture.app") is False


def test_ui_whitelist_protects_ancestors(tmp_path: Path) -> None:
    parent = tmp_path / "Caches/Example"
    model = SimpleNamespace(_whitelist=[str(parent / "Keep")])
    assert CleanPanel._is_path_whitelisted(model, str(parent))
    assert not CleanPanel._is_path_whitelisted(model, str(tmp_path / "Caches/Other"))


def test_uninstall_plan_survives_schema_round_trip() -> None:
    plan = UninstallPreview.from_json({
        "plan_id": "1234", "app": {"name": "Example"},
        "remnants": [{"path": "/fixture/profile", "selected": False, "reason": "personal_data"}],
    }).to_dict()
    assert plan.get("plan_id") == "1234"
    assert plan["remnants"][0].get("selected") is False


def test_analysis_partial_and_drilldown_survive_schema_round_trip() -> None:
    tree = AnalyzeTree.from_json({
        "scan_status": "partial", "total_items": 4,
        "nodes": [{"path": "/fixture/deep", "unscanned_children": True}],
        "structured_insights": [{"code": "total_scanned", "params": {"items": 4, "bytes": 0}}],
    })
    data = tree.to_dict()
    assert data.get("scan_status") == "partial"
    assert data["nodes"][0].get("unscanned_children") is True
    assert data.get("structured_insights")
