"""Real analyze CLI regressions for sparse data, coverage and bounded browsing."""

from __future__ import annotations

import ctypes
import errno
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import pytest
from tests._paths import REPO_ROOT
from tests.system_tools.conftest import go_bridge_env


def analyze(bridge_binary: Path, path: Path) -> tuple[subprocess.CompletedProcess[str], dict]:
    """Read the structured scan even when the scan returns a failure status."""
    result = subprocess.run(
        [str(bridge_binary), "analyze", str(path), "--json"],
        text=True,
        capture_output=True,
        timeout=20,
        check=False,
    )
    assert result.stdout.strip(), result.stderr
    return result, json.loads(result.stdout)


def test_sparse_uses_allocated_size_and_preserves_logical_size(bridge_binary: Path, tmp_path: Path) -> None:
    """Logical file length must not inflate disk usage for unallocated holes."""
    sparse = tmp_path / "sparse.bin"
    with sparse.open("wb") as handle:
        handle.truncate(1 << 30)
    _, tree = analyze(bridge_binary, tmp_path)
    assert tree["total_bytes"] == min(sparse.stat().st_size, sparse.stat().st_blocks * 512)
    assert tree["total_logical_bytes"] == 1 << 30
    assert tree["nodes"][0]["logical_bytes"] == 1 << 30
    assert tree["measurement_basis"] == "allocated_capped_deduplicated"


def test_hardlinks_deduplicate_across_siblings_and_depth_boundary(bridge_binary: Path, tmp_path: Path) -> None:
    """One inode must count once across separately traversed summary subtrees."""
    source = tmp_path / "a" / "b" / "c" / "d" / "e" / "original.bin"
    source.parent.mkdir(parents=True)
    source.write_bytes(os.urandom(1 << 20))
    other = tmp_path / "z" / "hardlink.bin"
    other.parent.mkdir()
    os.link(source, other)
    _, tree = analyze(bridge_binary, tmp_path)
    assert tree["total_bytes"] == 1 << 20
    assert tree["total_logical_bytes"] == 2 << 20
    assert sum(node["bytes"] for node in tree["nodes"]) == tree["total_bytes"]
    assert tree["total_items"] == 8
    assert tree["scan_status"] == "complete"


def test_all_direct_children_remain_browsable(bridge_binary: Path, tmp_path: Path) -> None:
    """An entry outside the largest 100 must still be returned to the UI."""
    for number in range(105):
        (tmp_path / f"file-{number:03d}").write_bytes(bytes(number + 1))
    _, tree = analyze(bridge_binary, tmp_path)
    assert len(tree["nodes"]) == 105
    assert {Path(node["path"]).name for node in tree["nodes"]} == {
        f"file-{number:03d}" for number in range(105)
    }
    assert sum(node["bytes"] for node in tree["nodes"]) == tree["total_bytes"]
    assert tree["total_items"] == 105


def test_deep_summary_exposes_rescan_and_complete_counts(bridge_binary: Path, tmp_path: Path) -> None:
    """The bounded tree must expose a directory with hidden children for rescan."""
    deep = tmp_path / "a" / "b" / "c" / "d" / "e" / "f"
    deep.mkdir(parents=True)
    (deep / "payload").write_bytes(b"payload")
    _, tree = analyze(bridge_binary, tmp_path)
    assert tree["total_items"] == 7
    node = tree["nodes"][0]
    materialized_depth = 1
    while node["children"]:
        assert not node["unscanned_children"]
        node = node["children"][0]
        materialized_depth += 1
    assert materialized_depth <= 4
    assert node["unscanned_children"]
    assert node["total_items"] > 1
    assert node["scan_status"] == "complete"
    _, rescanned = analyze(bridge_binary, Path(node["path"]))
    assert rescanned["nodes"]
    assert rescanned["total_bytes"] == 7


def test_unreadable_child_is_unavailable_and_root_partial(bridge_binary: Path, tmp_path: Path) -> None:
    """An unreadable subtree must not masquerade as a complete empty folder."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses Unix directory permissions")
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "hidden").write_bytes(b"hidden")
    (tmp_path / "readable").write_bytes(b"readable")
    locked.chmod(0)
    try:
        _, tree = analyze(bridge_binary, tmp_path)
    finally:
        locked.chmod(0o700)
    assert tree["scan_status"] == "partial"
    assert tree["total_bytes"] == 8
    node = next(node for node in tree["nodes"] if Path(node["path"]).name == "locked")
    assert node["scan_status"] == "unavailable"
    assert node["scan_error"]
    assert tree["errors"][0]["code"] == "permission_denied"
    assert tree["error_count"] == 1
    assert tree["total_items"] == 2


def test_unreadable_root_returns_unavailable_scan(bridge_binary: Path, tmp_path: Path) -> None:
    """Root permission failures must remain distinguishable from an empty scan."""
    if os.geteuid() == 0:
        pytest.skip("root bypasses Unix directory permissions")
    tmp_path.chmod(0)
    try:
        result, tree = analyze(bridge_binary, tmp_path)
    finally:
        tmp_path.chmod(0o700)
    assert result.returncode != 0
    assert tree["scan_status"] == "unavailable"
    assert tree["errors"][0]["code"] == "permission_denied"
    assert not tree["cancelled"]


def test_missing_root_returns_unavailable_scan(bridge_binary: Path, tmp_path: Path) -> None:
    """The nonzero CLI exit must preserve structured root failure details."""
    result, tree = analyze(bridge_binary, tmp_path / "missing")
    assert result.returncode != 0
    assert tree["scan_status"] == "unavailable"
    assert tree["errors"][0]["code"] == "not_found"
    assert tree["nodes"] == []


def test_structured_insights_supply_translation_parameters(bridge_binary: Path, tmp_path: Path) -> None:
    """UI insights need codes and data rather than English-only sentences."""
    (tmp_path / "file").write_bytes(b"a")
    _, tree = analyze(bridge_binary, tmp_path)
    structured = {item["code"]: item["params"] for item in tree["structured_insights"]}
    assert structured["total_scanned"] == {"items": 1, "bytes": 1, "logical_bytes": 1}
    assert structured["largest_item"]["name"] == "file"
    assert structured["largest_item"]["percentage"] == 100
    assert tree["insights"]


@pytest.mark.skipif(sys.platform != "darwin", reason="APFS clonefile is macOS-only")
def test_fully_shared_clones_count_once_and_edited_clone_counts_separately(
    bridge_binary: Path, tmp_path: Path
) -> None:
    """APFS shared clones must not inflate totals; edited clones stay estimates."""
    source = tmp_path / "a-original"
    source.write_bytes(os.urandom(1 << 20))
    library = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    library.clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    library.clonefile.restype = ctypes.c_int
    for name in ("b-clone", "c-clone", "d-edited"):
        result = library.clonefile(os.fsencode(source), os.fsencode(tmp_path / name), 0)
        if result:
            error = ctypes.get_errno()
            if error in (errno.ENOTSUP, errno.EXDEV):
                pytest.skip("temporary filesystem does not support clonefile")
            raise OSError(error, os.strerror(error))
    # APFS clone identity tracking requires extended attributes support (ATTR_CMNEXT_CLONEID).
    # If the temporary volume does not support clone mapping, getattrlist will not report shared blocks.
    attrlist = struct.pack("HHIIIII", 5, 0, 0, 0, 0, 0, 0x100 | 0x200)
    buf = bytearray(20)
    library.getattrlist.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_ulong]
    library.getattrlist.restype = ctypes.c_int
    probe_ret = library.getattrlist(os.fsencode(tmp_path / "b-clone"), attrlist, (ctypes.c_char * 20).from_buffer(buf), 20, 0x21)
    if probe_ret != 0 or struct.unpack("<I", buf[:4])[0] < 20 or not (struct.unpack("<IQQ", buf)[2] & 0x40):
        pytest.skip("temporary filesystem does not support APFS clone tracking (ATTR_CMNEXT_CLONEID)")
    with (tmp_path / "d-edited").open("r+b") as handle:
        handle.seek(100)
        handle.write(b"edit")
    os.link(source, tmp_path / "e-hardlink")
    (tmp_path / "f-independent").write_bytes(os.urandom(1 << 20))
    _, tree = analyze(bridge_binary, tmp_path)
    assert tree["total_bytes"] == 3 << 20
    assert tree["total_logical_bytes"] == 6 << 20


def test_cancelled_context_returns_structured_incomplete_scan(tmp_path: Path) -> None:
    """An already-cancelled scan must not publish a complete empty result."""
    repository = REPO_ROOT
    probe = tmp_path / "cancel.go"
    probe.write_text(
        '''package main
import (
    "context"
    "encoding/json"
    "fmt"
    "os"
    "github.com/aitobox/atbcmder/mole-bridge/cmd/analyze"
)
func main() {
    ctx, cancel := context.WithCancel(context.Background())
    cancel()
    tree, err := analyze.AnalyzePathContext(ctx, os.Args[1])
    if err == nil { panic("cancelled scan must return an error") }
    data, marshalErr := json.Marshal(tree)
    if marshalErr != nil { panic(marshalErr) }
    fmt.Println(string(data))
}
''',
        encoding="utf-8",
    )
    result = subprocess.run(
        ["go", "run", str(probe), str(tmp_path)],
        cwd=repository / "src/atbsys-bridge",
        env=go_bridge_env(),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    tree = json.loads(result.stdout)
    assert tree["cancelled"]
    assert tree["scan_status"] == "unavailable"
    assert tree["errors"][0]["code"] == "cancelled"
    assert tree["total_items"] == 0


def test_mid_scan_cancellation_preserves_partial_coverage(tmp_path: Path) -> None:
    """Cancellation after a measured file must not retain complete coverage."""
    repository = REPO_ROOT
    fixture = tmp_path / "files"
    fixture.mkdir()
    (fixture / "a").write_bytes(b"a")
    (fixture / "b").write_bytes(b"b")
    probe = tmp_path / "cancel-mid.go"
    probe.write_text(
        '''package main
import (
    "context"
    "encoding/json"
    "fmt"
    "os"
    "github.com/aitobox/atbcmder/mole-bridge/cmd/analyze"
)
// Cancel at a deterministic boundary after the first measured item.
type cancellingContext struct {
    context.Context
    cancel context.CancelFunc
    polls int
}
func (c *cancellingContext) Err() error {
    c.polls++
    if c.polls == 5 { c.cancel() }
    return c.Context.Err()
}
func main() {
    ctx, cancel := context.WithCancel(context.Background())
    defer cancel()
    boundary := &cancellingContext{Context: ctx, cancel: cancel}
    tree, err := analyze.AnalyzePathContext(boundary, os.Args[1])
    if err == nil { panic("cancelled scan must return an error") }
    data, marshalErr := json.Marshal(tree)
    if marshalErr != nil { panic(marshalErr) }
    fmt.Println(string(data))
}
''',
        encoding="utf-8",
    )
    result = subprocess.run(
        ["go", "run", str(probe), str(fixture)],
        cwd=repository / "src/atbsys-bridge",
        env=go_bridge_env(),
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    tree = json.loads(result.stdout)
    assert tree["cancelled"]
    assert tree["scan_status"] == "partial"
    assert tree["errors"][0]["code"] == "cancelled"
    assert tree["total_items"] == 1
    assert tree["total_bytes"] == 1
