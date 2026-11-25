"""Exercise real per-app selection, schema transport and scoped CLI discovery."""
from __future__ import annotations

import json
import os
from pathlib import Path
import plistlib
import subprocess

import pytest
from PySide6.QtCore import Qt

from atbcmder.core.atbsys.bridge import AtbSysBridge
from atbcmder.core.atbsys.schemas import CleanScanResult
from atbcmder.ui.system_tools.application_clean_view import ApplicationCleanView
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from tests._paths import REPO_ROOT

ROOT = REPO_ROOT


def scan_payload(home: Path) -> dict:
    return {
        "type": "clean_scan", "protocol_version": 2, "plan_id": "a" * 48,
        "scan_status": "complete", "categories": [], "total_bytes": 30,
        "items": [
            {"id": "alpha-cache", "app_id": "org.audit.alpha", "app_name": "Alpha", "category_id": "user_caches", "kind": "cache", "path": str(home / "alpha"), "size_bytes": 10, "size_known": True, "eligibility": "ready", "selected": True, "risk": "safe", "allocations": {"alpha-block": 10}},
            {"id": "beta-cache", "app_id": "org.audit.beta", "app_name": "Beta", "category_id": "user_caches", "kind": "cache", "path": str(home / "beta"), "size_bytes": 20, "size_known": True, "eligibility": "ready", "selected": True, "risk": "safe", "allocations": {"beta-block": 20}},
            {"id": "beta-live", "app_id": "org.audit.beta", "app_name": "Beta", "category_id": "user_caches", "kind": "cache", "path": str(home / "live"), "size_known": False, "eligibility": "kept", "reason_code": "app_running", "selected": False, "risk": "safe"},
        ],
    }


def test_scan_schema_retains_app_identity_and_blocked_reason(tmp_path: Path) -> None:
    parsed = CleanScanResult.from_json(scan_payload(tmp_path)).to_dict()
    assert len(parsed.get("items", [])) == 3, "per-app candidates must survive JSON transport"
    assert parsed["items"][2]["reason_code"] == "app_running"
    assert parsed["protocol_version"] == 2


def test_bridge_emits_full_scan_including_kept_items(qapp, tmp_path: Path) -> None:
    bridge = AtbSysBridge(binary_path="/usr/bin/true")
    signal = getattr(bridge, "clean_scan_ready", None)
    assert signal is not None, "UI must receive the full per-app scan, not only category summaries"
    results = []
    signal.connect(results.append)
    bridge._handle_clean_scan_output(json.dumps(scan_payload(tmp_path)))
    assert results[0].items[2].reason_code == "app_running"
    assert bridge._clean_plan_id == "a" * 48


def test_unchecking_one_app_keeps_the_other_and_preserves_selection_on_regroup(qapp, tmp_path: Path) -> None:
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    loader = getattr(panel, "load_scan_result", None)
    assert callable(loader), "cleaner needs an application selection view"
    loader(CleanScanResult.from_json(scan_payload(tmp_path)))
    view = panel.application_view
    view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    alpha = view.model.item(0, 0)
    assert alpha.text() == "Alpha"
    alpha.setCheckState(Qt.CheckState.Unchecked)
    assert panel.get_selected_clean_paths() == [str(tmp_path / "beta")]
    view.search.setText("Alpha")
    assert panel.get_selected_clean_paths() == [str(tmp_path / "beta")], "searching must not change hidden selections"
    view.set_grouping(ApplicationCleanView.GROUP_BY_CATEGORY)
    panel.retranslate_ui()
    assert panel.get_selected_clean_paths() == [str(tmp_path / "beta")]
    assert panel.execute_button.isEnabled()
    panel.close()


def test_parent_selection_cannot_enable_running_app_and_whitelist_filters_leaf(qapp, tmp_path: Path) -> None:
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    loader = getattr(panel, "load_scan_result", None)
    assert callable(loader)
    loader(CleanScanResult.from_json(scan_payload(tmp_path)))
    panel.application_view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    beta = panel.application_view.model.item(1, 0)
    beta.setCheckState(Qt.CheckState.Unchecked)
    beta.setCheckState(Qt.CheckState.Checked)
    assert str(tmp_path / "live") not in panel.get_selected_clean_paths()
    panel.set_whitelist([str(tmp_path / "beta")])
    assert panel.get_selected_clean_paths() == [str(tmp_path / "alpha")]
    panel.close()


@pytest.fixture(scope="module")
def binary(tmp_path_factory: pytest.TempPathFactory) -> Path:
    binary = tmp_path_factory.mktemp("per-app-helper") / "atbsys"
    subprocess.run(["go", "build", "-o", str(binary), "."], cwd=ROOT / "src/atbsys-bridge", env={**os.environ, "GOTOOLCHAIN": "go1.26.10"}, capture_output=True, check=True, timeout=180)
    return binary


def test_cli_discovers_editor_messaging_and_container_caches_without_user_data(binary: Path, tmp_path: Path) -> None:
    fixtures = {
        "Library/Application Support/Code/Cache/payload": "com.microsoft.VSCode",
        "Library/Application Support/Slack/Cache/payload": "com.tinyspeck.slackmacgap",
        "Library/Containers/com.tencent.xinWeChat/Data/Documents/app_data/log/output.log": "com.tencent.xinWeChat",
    }
    for relative in fixtures:
        file = tmp_path / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("disposable", encoding="utf-8")
    personal = tmp_path / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files/messages.db"
    personal.parent.mkdir(parents=True)
    personal.write_bytes(b"SQLite format 3\x00")
    app = tmp_path / "Applications/Visual Studio Code.app/Contents"
    app.mkdir(parents=True)
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.microsoft.VSCode", "CFBundleName": "Visual Studio Code"}))
    result = subprocess.run([str(binary), "clean", "--dry-run", "--home", str(tmp_path)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    items = json.loads(result.stdout).get("items", [])
    for relative, owner in fixtures.items():
        assert any(item["app_id"] == owner and (tmp_path / relative).is_relative_to(Path(item["path"])) for item in items), f"missing app cache: {relative}"
    assert not any(personal.is_relative_to(Path(item["path"])) for item in items)
    assert personal.exists()


def test_hardlinked_app_candidates_keep_shared_allocation_identity(binary: Path, tmp_path: Path) -> None:
    first = tmp_path / 'Library/Caches/org.first/payload'
    second = tmp_path / 'Library/Caches/org.second/payload'
    first.parent.mkdir(parents=True)
    second.parent.mkdir(parents=True)
    first.write_bytes(b'shared cache payload')
    os.link(first, second)
    result = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    ready = [item for item in json.loads(result.stdout).get('items', []) if item['eligibility'] == 'ready']
    assert len(ready) == 2
    assert ready[0]['allocations'] == ready[1]['allocations'], 'selection estimates must identify shared blocks instead of charging an arbitrary app'
    assert ready[0]['size_bytes'] == ready[1]['size_bytes'] > 0


def test_application_rule_cannot_execute_without_reviewed_plan(binary: Path, tmp_path: Path) -> None:
    cache = tmp_path / 'Library/Application Support/Code/Cache'
    cache.mkdir(parents=True)
    payload = cache / 'payload'
    payload.write_text('keep without plan', encoding='utf-8')
    result = subprocess.run([str(binary), 'clean', '--execute', str(cache), '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert payload.exists(), 'new app paths must never use the old unreviewed execution mode'
    assert result.returncode != 0 or json.loads(result.stdout.splitlines()[-1])['errors']


def test_application_starting_after_scan_is_kept_at_execution(binary: Path, tmp_path: Path) -> None:
    import signal

    app = tmp_path / 'Applications/ATBAuditGuard.app/Contents'
    executable = app / 'MacOS/Guard'
    executable.parent.mkdir(parents=True)
    executable.write_text('#!/bin/sh\n/bin/sleep 30 &\nwait\n', encoding='utf-8')
    executable.chmod(0o755)
    (app / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'org.atbaudit.guard', 'CFBundleName': 'ATBAuditGuard'}))
    cache = tmp_path / 'Library/Caches/org.atbaudit.guard'
    cache.mkdir(parents=True)
    (cache / 'payload').write_text('keep after app starts', encoding='utf-8')
    preview = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert preview.returncode == 0, preview.stderr
    scan = json.loads(preview.stdout)
    candidate = next(item for item in scan['items'] if item['path'] == str(cache))
    assert candidate['eligibility'] == 'ready', candidate['reason_code']
    plan = scan['plan_id']
    with subprocess.Popen([str(executable)], start_new_session=True) as running:
        try:
            result = subprocess.run([str(binary), 'clean', '--execute', '--plan-id', plan, str(cache), '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
            assert running.poll() is None, 'the fake app must remain alive throughout the probe'
            assert (cache / 'payload').exists(), result.stdout
            assert result.returncode != 0 or json.loads(result.stdout.splitlines()[-1])['errors']
        finally:
            os.killpg(running.pid, signal.SIGTERM)
            running.wait(timeout=5)


def test_zero_byte_reviewed_item_still_can_be_selected_and_stale_errors_disable_execution(qapp, tmp_path: Path) -> None:
    payload = scan_payload(tmp_path)
    payload['items'] = [payload['items'][0]]
    payload['items'][0]['size_bytes'] = 0
    payload['items'][0]['allocations'] = {'empty': 0}
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    panel.load_scan_result(CleanScanResult.from_json(payload))
    assert panel.execute_button.isEnabled(), 'valid zero-byte items are not the same as no selection'
    panel._on_bridge_error('test scan failed')
    assert not panel.execute_button.isEnabled(), 'errors must invalidate a stale reviewed selection'
    assert panel.get_selected_clean_paths() == []
    panel.close()


def test_shared_allocation_estimate_and_duplicate_ids_cannot_expand_selection(qapp, tmp_path: Path) -> None:
    payload = scan_payload(tmp_path)
    payload['items'] = payload['items'][:2]
    for item in payload['items']:
        item['allocations'] = {'shared-block': 20}
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    panel.load_scan_result(CleanScanResult.from_json(payload))
    panel.application_view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    assert panel.application_view.selected_bytes() == 20
    panel.application_view.model.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert panel.application_view.selected_bytes() == 20
    payload['items'][1]['id'] = payload['items'][0]['id']
    panel.load_scan_result(CleanScanResult.from_json(payload))
    panel.application_view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    assert panel.get_selected_clean_paths() == []
    assert not panel.execute_button.isEnabled()
    panel.close()


def test_reviewed_execution_removes_only_one_of_two_app_caches(binary: Path, tmp_path: Path) -> None:
    paths = [tmp_path / 'Library/Caches/org.atbaudit.alpha', tmp_path / 'Library/Caches/org.atbaudit.beta']
    for path in paths:
        path.mkdir(parents=True)
        (path / 'payload').write_text('disposable', encoding='utf-8')
    preview = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert preview.returncode == 0, preview.stderr
    result = subprocess.run([str(binary), 'clean', '--execute', '--plan-id', json.loads(preview.stdout)['plan_id'], str(paths[1]), '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout.splitlines()[-1])['errors']
    assert (paths[0] / 'payload').exists()
    assert not paths[1].exists()


def test_same_display_name_apps_have_independent_checkboxes(qapp, tmp_path: Path) -> None:
    payload = scan_payload(tmp_path)
    payload["items"] = payload["items"][:2]
    for item in payload["items"]:
        item["app_name"] = "Same name"
    panel = CleanPanel(whitelist_file=tmp_path / "whitelist")
    panel.load_scan_result(CleanScanResult.from_json(payload))
    panel.application_view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    assert panel.application_view.model.rowCount() == 2
    panel.application_view.model.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
    assert len(panel.get_selected_clean_paths()) == 1
    panel.close()


def test_inaccessible_rule_root_is_reported_as_partial(binary: Path, tmp_path: Path) -> None:
    root = tmp_path / "Library/Application Support/Slack"
    (root / "Cache").mkdir(parents=True)
    (root / "Cache/payload").write_text("cache", encoding="utf-8")
    root.chmod(0)
    try:
        result = subprocess.run([str(binary), "clean", "--dry-run", "--home", str(tmp_path)], capture_output=True, text=True, timeout=25)
        assert result.returncode == 0, result.stderr
        scan = json.loads(result.stdout)
        assert scan["scan_status"] == "partial"
        assert any(item["reason_code"] == "unavailable" and item["app_id"] == "com.tinyspeck.slackmacgap" for item in scan["items"])
    finally:
        root.chmod(0o700)


def test_renamed_running_app_outside_applications_is_kept(binary: Path, tmp_path: Path) -> None:
    import signal

    app = tmp_path / "Downloads/Renamed Editor.app/Contents"
    executable = app / "MacOS/Guard"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\n/bin/sleep 30 &\nwait\n", encoding="utf-8")
    executable.chmod(0o755)
    (app / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "com.microsoft.VSCode", "CFBundleName": "Renamed Editor"}))
    cache = tmp_path / "Library/Application Support/Code/Cache"
    cache.mkdir(parents=True)
    (cache / "payload").write_text("keep while editor runs", encoding="utf-8")
    with subprocess.Popen([str(executable)], start_new_session=True) as running:
        try:
            result = subprocess.run([str(binary), "clean", "--dry-run", "--home", str(tmp_path)], capture_output=True, text=True, timeout=25)
            assert running.poll() is None
            items = json.loads(result.stdout)["items"]
            matching = [item for item in items if item["path"] == str(cache)]
            assert matching and matching[0]["eligibility"] == "kept"
            assert matching[0]["reason_code"] == "app_running"
        finally:
            os.killpg(running.pid, signal.SIGTERM)
            running.wait(timeout=5)


def test_application_cleaning_messages_are_translated_in_all_catalogs() -> None:
    import gettext

    messages = ('Group by application', 'Group by category', 'Unidentified caches', 'Application is running', 'Cannot access this item', 'Scan completed. Select items to clean.')
    catalogs = list((ROOT / 'src/atbcmder/locale').glob('*/LC_MESSAGES/atbcmder.mo'))
    assert len(catalogs) == 31
    for path in catalogs:
        with path.open('rb') as stream:
            catalog = gettext.GNUTranslations(stream)
        for message in messages:
            assert catalog.gettext(message) != message, f'{path.parents[1].name}: {message}'


def test_uuid_container_uses_verified_application_metadata(binary: Path, tmp_path: Path) -> None:
    container = tmp_path / 'Library/Containers/12345678-1234-1234-1234-123456789abc'
    cache = container / 'Data/Library/Caches'
    cache.mkdir(parents=True)
    (cache / 'payload').write_text('disposable', encoding='utf-8')
    (container / '.com.apple.containermanagerd.metadata.plist').write_bytes(plistlib.dumps({'MCMMetadataIdentifier': 'com.tencent.xinWeChat'}))
    result = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    items = json.loads(result.stdout)['items']
    assert any(item['path'] == str(cache) and item['app_id'] == 'com.tencent.xinWeChat' for item in items)
    (container / '.com.apple.containermanagerd.metadata.plist').write_bytes(plistlib.dumps({'MCMMetadataIdentifier': 'org.unrelated.application'}))
    result = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert not any(item['path'] == str(cache) and item['eligibility'] == 'ready' for item in json.loads(result.stdout)['items'])


def test_safe_cache_leaf_can_be_reviewed_without_authorizing_database_sibling(binary: Path, tmp_path: Path) -> None:
    root = tmp_path / 'Library/Caches/org.atbaudit.mixed'
    cache = root / 'Cache'
    cache.mkdir(parents=True)
    (cache / 'payload').write_text('disposable', encoding='utf-8')
    database = root / 'persistent.db'
    database.write_bytes(b'SQLite format 3\x00')
    preview = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    scan = json.loads(preview.stdout)
    assert any(item['path'] == str(cache) and item['eligibility'] == 'ready' for item in scan['items'])
    result = subprocess.run([str(binary), 'clean', '--execute', '--plan-id', scan['plan_id'], str(cache), '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout.splitlines()[-1])['errors']
    assert database.exists()
    assert not cache.exists()


def test_full_bridge_scan_is_not_overwritten_by_legacy_category_signal(qapp, tmp_path: Path) -> None:
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    bridge = AtbSysBridge.instance()
    bridge._handle_clean_scan_output(json.dumps(scan_payload(tmp_path)))
    assert panel._full_scan is not None, 'the compatibility list signal must not replace the per-app scan'
    assert panel.application_view.model.rowCount() == 1  # 1 category: user_caches by default
    assert set(panel.get_selected_clean_paths()) == {str(tmp_path / 'alpha'), str(tmp_path / 'beta')}
    panel.application_view.set_grouping(ApplicationCleanView.GROUP_BY_APPLICATION)
    assert panel.application_view.model.rowCount() == 2  # 2 apps: Alpha, Beta
    panel.close()


@pytest.mark.parametrize('relative', ['Library/Caches/com.spotify.client/offline.bnk', '.cache/huggingface/hub/model.safetensors', 'Library/Caches/org.models/local.gguf'])
def test_offline_media_and_models_are_not_selected_as_app_junk(binary: Path, tmp_path: Path, relative: str) -> None:
    valuable = tmp_path / relative
    valuable.parent.mkdir(parents=True)
    valuable.write_bytes(b'valuable offline payload')
    result = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert not any(valuable.is_relative_to(Path(item['path'])) and item['eligibility'] == 'ready' for item in json.loads(result.stdout)['items'])
    assert valuable.exists()


def test_closing_cleaner_cancels_its_running_scan(qapp, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import sys

    helper = tmp_path / 'atbsys'
    helper.write_text('#!' + sys.executable + '\nimport time\ntime.sleep(30)\n', encoding='utf-8')
    helper.chmod(0o755)
    bridge = AtbSysBridge(binary_path=helper)
    monkeypatch.setattr(AtbSysBridge, '_instance', bridge)
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    panel.start_scan()
    proc = bridge._clean_process
    assert proc is not None and proc.waitForStarted(2000)
    try:
        panel.close()
        assert bridge._clean_process is None, 'closing the dialog must stop the scan it started'
    finally:
        bridge.cancel_clean()


def test_optional_app_cache_shows_its_warning(qapp, tmp_path: Path) -> None:
    from atbcmder.core.i18n import tr

    payload = scan_payload(tmp_path)
    payload['items'] = payload['items'][:1]
    payload['items'][0].update(risk='warning', selected=False)
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    panel.load_scan_result(CleanScanResult.from_json(payload))
    group = panel.application_view.model.item(0, 0).child(0, 0)
    assert group.child(0, 2).text() == tr('Warning')
    assert not panel.execute_button.isEnabled()
    panel.close()


def test_known_idle_app_can_actually_be_selected_with_real_process_probe(binary: Path, tmp_path: Path) -> None:
    contents = tmp_path / 'Applications/ATBAuditIdle.app/Contents'
    contents.mkdir(parents=True)
    (contents / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'org.atbaudit.idle', 'CFBundleName': 'ATBAuditIdle'}))
    cache = tmp_path / 'Library/Caches/org.atbaudit.idle'
    cache.mkdir(parents=True)
    (cache / 'payload').write_text('disposable', encoding='utf-8')
    result = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    item = next(item for item in json.loads(result.stdout)['items'] if item['path'] == str(cache))
    assert item['app_id'] == 'org.atbaudit.idle'
    assert item['eligibility'] == 'ready', item['reason_code']
    assert item['selected']


def test_large_reviewed_cleanup_can_finish_while_rechecking_activity(binary: Path, tmp_path: Path) -> None:
    cache = tmp_path / 'Library/Caches/org.atbaudit.large'
    cache.mkdir(parents=True)
    for index in range(300):
        (cache / f'payload-{index:03d}').write_text('disposable', encoding='utf-8')
    preview = subprocess.run([str(binary), 'clean', '--dry-run', '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    scan = json.loads(preview.stdout)
    assert any(item['path'] == str(cache) and item['eligibility'] == 'ready' for item in scan['items'])
    result = subprocess.run([str(binary), 'clean', '--execute', '--plan-id', scan['plan_id'], str(cache), '--home', str(tmp_path)], capture_output=True, text=True, timeout=25)
    assert result.returncode == 0, result.stderr
    assert not json.loads(result.stdout.splitlines()[-1])['errors'], result.stdout
    assert not cache.exists()


def test_group_with_unmeasured_items_does_not_claim_a_complete_size(qapp, tmp_path: Path) -> None:
    from atbcmder.core.i18n import tr

    payload = scan_payload(tmp_path)
    payload['items'] = [payload['items'][2]]
    panel = CleanPanel(whitelist_file=tmp_path / 'whitelist')
    panel.load_scan_result(CleanScanResult.from_json(payload))
    assert panel.application_view.model.item(0, 1).text() == tr('Unknown')
    assert panel.application_view.model.item(0, 0).child(0, 1).text() == tr('Unknown')
    panel.close()
