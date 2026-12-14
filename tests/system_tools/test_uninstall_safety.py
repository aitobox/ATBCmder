"""Protect application ownership, reviewed plans and personal data on uninstall."""

import json
import os
from pathlib import Path
import plistlib
import subprocess
from tests._platform import macos_only


def make_app(home: Path, name: str = "Audit", bundle: str = "org.atbaudit.app") -> Path:
    """Create an inert application under a temporary home."""
    path = home / "Applications" / f"{name}.app"
    contents = path / "Contents"
    contents.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": name, "CFBundleIdentifier": bundle,
    }))
    return path


def put(path: Path) -> Path:
    """Write a fixture payload whose survival is independently checked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("irreplaceable fixture", encoding="utf-8")
    return path


def call(binary: Path, home: Path, *args: str, plan: dict | None = None) -> tuple[subprocess.CompletedProcess[str], dict]:
    """Run only against the explicitly supplied temporary home."""
    process = subprocess.run(
        [str(binary), "uninstall", *args, "--home", str(home)],
        input=json.dumps(plan) if plan is not None else None,
        capture_output=True, text=True, timeout=30,
    )
    lines = process.stdout.strip().splitlines()
    return process, json.loads(lines[-1]) if lines else {}


@macos_only("uninstalls a .app from /Applications")
def test_prefix_neighbor_is_not_a_remnant(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    neighbor = put(tmp_path / "Library/Containers/org.atbaudit.application/Data/keep")
    _, preview = call(bridge_binary, tmp_path, "--dry-run", str(app))
    assert str(neighbor.parents[1]) not in [r["path"] for r in preview["remnants"]]


@macos_only("uninstalls a .app from /Applications")
def test_sibling_installation_keeps_shared_cache(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    sibling = make_app(tmp_path, "Audit Copy")
    cache = put(tmp_path / "Library/Caches/org.atbaudit.app/cache")
    process, result = call(bridge_binary, tmp_path, "--execute", str(app))
    assert process.returncode == 0, process.stderr
    assert result["success"]
    assert sibling.exists()
    assert cache.exists()


@macos_only("uninstalls a .app from /Applications")
def test_steam_library_is_never_automatically_removed(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path, "Steam", "com.valvesoftware.steam")
    game = put(tmp_path / "Library/Application Support/Steam/steamapps/common/game/save")
    _, result = call(bridge_binary, tmp_path, "--execute", str(app))
    assert result["success"]
    assert game.exists()


@macos_only("uninstalls a .app from /Applications")
def test_application_support_is_kept_by_default(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    data = put(tmp_path / "Library/Application Support/Audit/authored-data")
    _, preview = call(bridge_binary, tmp_path, "--dry-run", str(app))
    personal = next(r for r in preview["remnants"] if r["path"] == str(data.parent))
    assert personal.get("selected") is False
    _, _ = call(bridge_binary, tmp_path, "--execute", str(app))
    assert data.exists()


@macos_only("uninstalls a .app from /Applications")
def test_failed_app_removal_preserves_data(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    cache = put(tmp_path / "Library/Caches/org.atbaudit.app/cache")
    contents = app / "Contents"
    contents.chmod(0o500)
    try:
        _, result = call(bridge_binary, tmp_path, "--execute", str(app))
        assert not result["success"]
        assert cache.exists()
    finally:
        contents.chmod(0o700)


def test_unknown_identity_does_not_authorize_wide_cleanup(bridge_binary: Path, tmp_path: Path) -> None:
    data = put(tmp_path / "Library/Caches/org.atbaudit.other/keep")
    process, _ = call(bridge_binary, tmp_path, "--execute", "org.atbaudit")
    assert process.returncode != 0
    assert data.exists()


@macos_only("uninstalls a .app from /Applications")
def test_plist_date_and_nested_identifier_keep_root_identity(bridge_binary: Path, tmp_path: Path) -> None:
    from datetime import datetime
    app = make_app(tmp_path)
    (app / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "A_Nested": {"CFBundleIdentifier": "org.atbaudit.wrong"},
        "BuildDate": datetime(2026, 10, 24),
        "CFBundleDisplayName": "Fish & Chips", "CFBundleIdentifier": "org.atbaudit.actual",
    }))
    _, preview = call(bridge_binary, tmp_path, "--dry-run", str(app))
    assert preview["app"]["bundle_id"] == "org.atbaudit.actual"
    assert preview["app"]["name"] == "Fish & Chips"


@macos_only("uninstalls a .app from /Applications")
def test_reviewed_plan_survives_bundle_trash_without_finding_new_paths(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    cache = put(tmp_path / "Library/Caches/org.atbaudit.app/cache")
    _, plan = call(bridge_binary, tmp_path, "--dry-run", str(app))
    app.rename(tmp_path / "Trashed.app")
    unreviewed = put(tmp_path / "Library/Logs/org.atbaudit.app/new")
    process, result = call(bridge_binary, tmp_path, "--execute", str(app), "--remnants-only", "--plan-stdin", plan=plan)
    assert process.returncode == 0, process.stderr
    assert result["success"]
    reviewed = next(r for r in plan["remnants"] if r["path"] == str(cache.parent))
    if reviewed["selected"]:
        assert not cache.exists()
    else:
        # The CLI also inventories the machine's application directories. An
        # unreadable/truncated inventory must retain this possibly shared cache.
        assert reviewed["reason"] == "shared_data"
        assert cache.exists()
    assert unreviewed.exists()


@macos_only("uninstalls a .app from /Applications")
def test_uninstall_preview_deduplicates_hardlinks_across_remnants(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    cache = put(tmp_path / "Library/Caches/org.atbaudit.app/payload")
    logs = tmp_path / "Library/Logs/org.atbaudit.app/payload"
    logs.parent.mkdir(parents=True)
    os.link(cache, logs)
    _, preview = call(bridge_binary, tmp_path, "--dry-run", str(app))
    size = min(cache.stat().st_size, cache.stat().st_blocks * 512)
    assert sum(r["size_bytes"] for r in preview["remnants"]) == size


def test_redirected_application_metadata_cannot_authorize_remnant_removal(bridge_binary: Path, tmp_path: Path) -> None:
    app = make_app(tmp_path)
    contents = tmp_path / "redirected-contents"
    (app / "Contents").rename(contents)
    (app / "Contents").symlink_to(contents, target_is_directory=True)
    cache = put(tmp_path / "Library/Caches/org.atbaudit.app/valuable")
    process, _ = call(bridge_binary, tmp_path, "--execute", str(app))
    assert process.returncode != 0
    assert cache.exists()
    assert (contents / "Info.plist").exists()
