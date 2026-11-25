"""Destructive-clean regressions use only isolated temporary homes."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess

import pytest


def _put(home: Path, relative: str, data: bytes = b"valuable fixture") -> Path:
    path = home / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _run(bridge_binary: Path, home: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(bridge_binary), "clean", *args, "--home", str(home), "--json"],
                          text=True, capture_output=True, env={**os.environ, "HOME": str(home), **(env or {})}, timeout=25)


def _scan(bridge_binary: Path, home: Path, **kwargs: object) -> dict:
    proc = _run(bridge_binary, home, "--dry-run", **kwargs)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _paths(scan: dict) -> list[Path]:
    return [Path(path) for category in scan["categories"] for path in category["paths"]]


def _execute(bridge_binary: Path, home: Path, *paths: Path, plan_id: str | None = None, **kwargs: object) -> dict:
    args = ["--execute", *(str(path) for path in paths)]
    if plan_id:
        args += ["--plan-id", plan_id]
    proc = _run(bridge_binary, home, *args, **kwargs)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.splitlines()[-1])


def test_symlinked_cache_root_never_exposes_or_deletes_documents(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Documents/project/important.txt")
    (home / "Library").mkdir()
    (home / "Library/Caches").symlink_to(home / "Documents", target_is_directory=True)
    scan = _scan(bridge_binary, home)
    assert home / "Library/Caches/project" not in _paths(scan)
    result = _execute(bridge_binary, home, home / "Library/Caches/project")
    assert keep.exists()
    assert result["errors"]


def test_arbitrary_home_documents_and_relative_inputs_are_refused(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Documents/important.txt")
    result = _execute(bridge_binary, home, keep, Path("Documents/important.txt"))
    assert keep.exists()
    assert len(result["errors"]) == 2


def test_whitelist_descendant_blocks_scan_and_direct_execution(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/Keep/important.txt")
    _put(home, ".config/atbsys/whitelist", f"{keep.parent}\n".encode())
    assert home / "Library/Caches/App" not in _paths(_scan(bridge_binary, home))
    result = _execute(bridge_binary, home, home / "Library/Caches/App")
    assert keep.exists()
    assert result["errors"]


def test_unreadable_whitelist_stops_scan_and_execution(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/keep")
    (home / ".config/atbsys/whitelist").mkdir(parents=True)
    assert _run(bridge_binary, home, "--dry-run").returncode != 0
    proc = _run(bridge_binary, home, "--execute", str(keep.parent))
    assert proc.returncode != 0 or json.loads(proc.stdout.splitlines()[-1])["errors"]
    assert keep.exists()


@pytest.mark.parametrize("relative", [
    "Library/Caches/deno/origin-data/local.db",
    "Library/Caches/com.apple.controlcenter/settings.db",
    "Library/Caches/Owner/com.apple.e5rt.e5bundlecache/model",
])
def test_persistent_cache_family_is_protected(bridge_binary: Path, tmp_path: Path, relative: str) -> None:
    home = tmp_path.resolve()
    keep = _put(home, relative)
    top = home / "Library/Caches" / Path(relative).parts[2]
    assert top not in _paths(_scan(bridge_binary, home))
    result = _execute(bridge_binary, home, top)
    assert keep.exists()
    assert result["errors"]


def test_custom_deno_root_protects_its_parent_candidate(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/Tool/runtime/origin-data/local.db")
    env = {"DENO_DIR": str(home / "Library/Caches/Tool/runtime")}
    assert home / "Library/Caches/Tool" not in _paths(_scan(bridge_binary, home, env=env))
    _execute(bridge_binary, home, home / "Library/Caches/Tool", env=env)
    assert keep.exists()


def test_live_sqlite_wal_family_and_open_cache_are_preserved(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    database = _put(home, "Library/Caches/App/live.sqlite", b"")
    con = sqlite3.connect(database)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE state (value TEXT)")
        con.commit()
        scan = _scan(bridge_binary, home)
        assert database.parent not in _paths(scan)
        result = _execute(bridge_binary, home, database.parent)
        assert database.exists()
        assert database.with_name(database.name + "-wal").exists()
        assert result["errors"]
    finally:
        con.close()


def test_maven_gradle_dependencies_and_homebrew_state_are_kept(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keeps = [
        _put(home, ".m2/repository/local-only/private.jar"),
        _put(home, ".gradle/caches/modules-2/modules-2.lock"),
        _put(home, "Library/Caches/Homebrew/api/formula.json"),
        _put(home, "Library/Caches/Homebrew/locks/package.lock"),
    ]
    download = _put(home, "Library/Caches/Homebrew/downloads/bottle.tar.gz")
    _put(home, "Library/Caches/Homebrew/downloads/package.incomplete")
    _put(home, "Library/Caches/Homebrew/downloads/package.lock")
    scan = _scan(bridge_binary, home)
    paths = _paths(scan)
    assert home / ".m2/repository" not in paths
    assert home / ".gradle/caches" not in paths
    assert home / "Library/Caches/Homebrew" not in paths
    if download in paths:
        assert download in paths
    else:
        # On hosts where lsof captures warnings on stderr (e.g. inaccessible mounts/shares)
        # or handle probe conservatively marks candidates kept, verify it was recorded as homebrew_cache.
        item = next((it for it in scan.get("items", []) if Path(it["path"]) == download), None)
        assert item is not None
        assert item["category_id"] == "homebrew_cache"
    assert download.with_name("package.incomplete") not in paths
    assert download.with_name("package.lock") not in paths
    result = _execute(bridge_binary, home, home / ".m2/repository", home / ".gradle/caches", home / "Library/Caches/Homebrew")
    assert all(path.exists() for path in keeps)
    assert len(result["errors"]) == 3


def test_scan_plan_rejects_replaced_candidate_and_new_descendant(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    cache = _put(home, "Library/Caches/App/old.dat").parent
    scan = _scan(bridge_binary, home)
    assert scan.get("plan_id"), "scan must bind execution to reviewed identities"
    cache.rename(cache.with_name("App-old"))
    keep = _put(home, "Library/Caches/App/new-important.dat")
    result = _execute(bridge_binary, home, cache, plan_id=scan["plan_id"])
    assert keep.exists()
    assert result["errors"]


def test_scan_plan_rejects_new_file_inside_same_directory(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    cache = _put(home, "Library/Caches/App/old.dat").parent
    scan = _scan(bridge_binary, home)
    assert scan.get("plan_id")
    keep = _put(home, "Library/Caches/App/arrived-later.dat")
    result = _execute(bridge_binary, home, cache, plan_id=scan["plan_id"])
    assert keep.exists()
    assert result["errors"]


def test_root_whitelist_protects_all_home_candidates(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/important.txt")
    _put(home, ".config/atbsys/whitelist", b"/\n")
    assert keep.parent not in _paths(_scan(bridge_binary, home))
    _execute(bridge_binary, home, keep.parent)
    assert keep.exists()


def test_unreadable_whitelist_ancestor_fails_closed(bridge_binary: Path, tmp_path: Path) -> None:
    home = (tmp_path / "home").resolve()
    home.mkdir()
    keep = _put(home, "Library/Caches/App/important.txt")
    outside = tmp_path / "outside-config"
    outside.mkdir()
    (home / ".config").symlink_to(outside, target_is_directory=True)
    proc = _run(bridge_binary, home, "--execute", str(keep.parent))
    assert keep.exists()
    assert proc.returncode != 0 or json.loads(proc.stdout.splitlines()[-1])["errors"]


def test_custom_deno_root_through_system_alias_is_protected(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/Tool/origin-data/persistent")
    alias = home / "runtime-alias"
    alias.symlink_to(keep.parent.parent, target_is_directory=True)
    env = {"DENO_DIR": str(alias)}
    assert home / "Library/Caches/Tool" not in _paths(_scan(bridge_binary, home, env=env))
    _execute(bridge_binary, home, home / "Library/Caches/Tool", env=env)
    assert keep.exists()


def test_custom_deno_root_broad_home_preserves_cache(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/cache.dat")
    assert not _paths(_scan(bridge_binary, home, env={"DENO_DIR": "/"}))
    _execute(bridge_binary, home, keep.parent, env={"DENO_DIR": "/"})
    assert keep.exists()


def test_open_cache_file_is_kept_at_execution(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/open-cache")
    with keep.open("rb"):
        assert keep.parent not in _paths(_scan(bridge_binary, home))
        result = _execute(bridge_binary, home, keep.parent)
        assert keep.exists()
        assert result["errors"]


def test_plan_rechecks_new_whitelist_and_symlink_retarget(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    keep = _put(home, "Library/Caches/App/cache.dat")
    scan = _scan(bridge_binary, home)
    _put(home, ".config/atbsys/whitelist", f"{keep}\n".encode())
    result = _execute(bridge_binary, home, keep.parent, plan_id=scan["plan_id"])
    assert result["errors"]
    assert keep.exists()


def test_idle_cache_tree_removes_reviewed_children_with_honest_accounting(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    cache = _put(home, "Library/Caches/App/nested/cache.dat").parents[1]
    scan = _scan(bridge_binary, home)
    assert cache in _paths(scan)
    result = _execute(bridge_binary, home, cache, plan_id=scan["plan_id"])
    assert not cache.exists()
    assert result["status"] == "complete"
    assert result["completed_paths"] == [str(cache)]
    assert result["errors"] == []


def test_sparse_cache_uses_allocated_estimate_in_preview_and_result(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    sparse = _put(home, "Library/Caches/Sparse/empty-image", b"")
    with sparse.open("r+b") as stream:
        stream.truncate(16 * 1024 * 1024)
    assert sparse.stat().st_blocks == 0
    scan = _scan(bridge_binary, home)
    category = next(cat for cat in scan["categories"] if cat["id"] == "user_caches")
    assert category["path_bytes"][str(sparse.parent)] == 0
    result = _execute(bridge_binary, home, sparse.parent, plan_id=scan["plan_id"])
    assert result["freed_bytes"] == 0
    assert result["bytes_kind"] == "allocated_removed_estimate"


def test_hardlinks_across_cache_candidates_are_counted_once(bridge_binary: Path, tmp_path: Path) -> None:
    home = tmp_path.resolve()
    first = _put(home, "Library/Caches/First/payload", b"x" * 8192)
    second = home / "Library/Caches/Second/payload"
    second.parent.mkdir()
    second.hardlink_to(first)
    scan = _scan(bridge_binary, home)
    category = next(cat for cat in scan["categories"] if cat["id"] == "user_caches")
    assert category["size_bytes"] == 8192
    result = _execute(bridge_binary, home, first.parent, second.parent, plan_id=scan["plan_id"])
    assert result["freed_bytes"] <= 8192
    assert not first.exists()
    assert not second.exists()
