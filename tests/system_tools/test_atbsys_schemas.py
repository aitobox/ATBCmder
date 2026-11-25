"""Tests for ATBSys system tools dataclass schemas."""

from atbcmder.core.atbsys.schemas import (
    AppInfo,
    AppRemnant,
    AnalyzeNode,
    AnalyzeTree,
    BatteryInfo,
    BridgeVersion,
    CleanCategory,
    CleanItem,
    CleanProgress,
    CleanResult,
    CleanScanResult,
    CpuInfo,
    DiskInfo,
    GpuInfo,
    MemInfo,
    NetworkInfo,
    ProcessInfo,
    StatusSnapshot,
    UninstallPreview,
)


def test_status_snapshot_deserialization():
    """Verify StatusSnapshot deserialization from full valid JSON dictionary."""
    data = {
        "type": "status",
        "ts": 1726574170,
        "cpu": {"usage": 12.3, "cores": 10, "model": "Apple M3"},
        "memory": {"used_gb": 14.2, "total_gb": 18.0, "pressure": "nominal"},
        "disk": [{"mount": "/", "used_gb": 312.4, "total_gb": 994.6}],
        "network": {"rx_bps": 1024000, "tx_bps": 512000, "interface": "en0"},
        "gpu": {"usage": 5.0, "model": "Apple M3"},
        "battery": {"pct": 82, "charging": False, "health": "normal"},
        "top_processes": [{"pid": 1, "name": "launchd", "cpu_pct": 0.1, "mem_mb": 15.0}],
    }
    snap = StatusSnapshot.from_json(data)
    assert snap.type == "status"
    assert snap.ts == 1726574170
    assert snap.cpu.usage == 12.3
    assert snap.cpu.cores == 10
    assert snap.cpu.model == "Apple M3"
    assert snap.memory.used_gb == 14.2
    assert snap.memory.total_gb == 18.0
    assert snap.memory.pressure == "nominal"
    assert len(snap.disk) == 1
    assert snap.disk[0].mount == "/"
    assert snap.disk[0].used_gb == 312.4
    assert snap.network.rx_bps == 1024000
    assert snap.network.tx_bps == 512000
    assert snap.network.interface == "en0"
    assert snap.gpu is not None
    assert snap.gpu.usage == 5.0
    assert snap.battery is not None
    assert snap.battery.pct == 82
    assert snap.battery.charging is False
    assert len(snap.top_processes) == 1
    assert snap.top_processes[0].name == "launchd"
    assert snap.top_processes[0].pid == 1


def test_status_snapshot_with_null_and_missing_fields():
    """Verify StatusSnapshot gracefully handles null GPU/battery and missing fields."""
    data = {
        "type": "status",
        "ts": 100,
        "cpu": {"usage": 20.0},  # missing cores and model
        "memory": {"used_gb": 8.0, "total_gb": 16.0},
        "disk": [],
        "network": {"rx_bps": 0, "tx_bps": 0, "interface": "en0"},
        "gpu": None,
        "battery": None,
        "top_processes": [],
    }
    snap = StatusSnapshot.from_json(data)
    assert snap.cpu.usage == 20.0
    assert snap.cpu.cores == 0
    assert snap.cpu.model == ""
    assert snap.gpu is None
    assert snap.battery is None
    assert snap.disk == []
    assert snap.top_processes == []


def test_status_snapshot_direct_instantiation():
    """Verify StatusSnapshot can be instantiated directly with keyword arguments."""
    snap = StatusSnapshot(
        ts=1,
        cpu=CpuInfo(usage=45.0, cores=8, model="M1"),
        memory=MemInfo(used_gb=10.0, total_gb=16.0, pressure="nominal"),
        disk=[],
        network=NetworkInfo(rx_bps=1048576, tx_bps=524288, interface="en0"),
        gpu=None,
        battery=None,
        top_processes=[],
    )
    assert snap.ts == 1
    assert snap.cpu.usage == 45.0
    assert snap.memory.used_gb == 10.0
    assert snap.network.rx_bps == 1048576


def test_mem_and_disk_info_properties():
    """Verify percent properties and zero division protections."""
    mem = MemInfo(used_gb=8.0, total_gb=16.0)
    assert mem.percent == 50.0

    mem_zero = MemInfo(used_gb=0.0, total_gb=0.0)
    assert mem_zero.percent == 0.0

    disk = DiskInfo(mount="/", used_gb=250.0, total_gb=1000.0)
    assert disk.percent == 25.0

    disk_zero = DiskInfo(mount="/", used_gb=10.0, total_gb=0.0)
    assert disk_zero.percent == 0.0


def test_analyze_tree_and_node_deserialization():
    """Verify hierarchical AnalyzeTree and AnalyzeNode deserialization."""
    data = {
        "type": "analyze",
        "root": "/Users/test",
        "total_bytes": 53687091200,
        "nodes": [
            {
                "path": "Downloads",
                "bytes": 2147483648,
                "is_file": False,
                "children": [
                    {"path": "installer.dmg", "bytes": 1073741824, "is_file": True, "children": []}
                ],
            }
        ],
        "insights": ["Downloads folder accounts for 40% of scanned space"],
    }
    tree = AnalyzeTree.from_json(data)
    assert tree.type == "analyze"
    assert tree.root == "/Users/test"
    assert tree.total_bytes == 53687091200
    assert len(tree.nodes) == 1

    node = tree.nodes[0]
    assert node.path == "Downloads"
    assert node.bytes == 2147483648
    assert node.is_file is False
    assert len(node.children) == 1

    child = node.children[0]
    assert child.path == "installer.dmg"
    assert child.bytes == 1073741824
    assert child.is_file is True
    assert child.children == []


def test_analyze_node_direct_instantiation():
    """Verify AnalyzeTree and AnalyzeNode direct instantiation."""
    tree = AnalyzeTree(
        root="/tmp",
        total_bytes=1000,
        nodes=[AnalyzeNode(path="a.txt", bytes=600, children=[], is_file=True)],
        insights=["Top folder: a.txt"],
    )
    assert tree.root == "/tmp"
    assert tree.total_bytes == 1000
    assert len(tree.nodes) == 1
    assert tree.nodes[0].path == "a.txt"
    assert tree.nodes[0].bytes == 600
    assert tree.nodes[0].is_file is True


def test_clean_category_deserialization_and_defaults():
    """Verify CleanCategory deserialization and defaults."""
    cat = CleanCategory(
        id="caches",
        name="App Caches",
        risk="safe",
        items=10,
        size_bytes=1048576,
        paths=["/path/1", "/path/2"],
    )
    assert cat.id == "caches"
    assert cat.name == "App Caches"
    assert cat.risk == "safe"
    assert cat.items == 10
    assert cat.size_bytes == 1048576
    assert cat.selected is True

    cat_json = CleanCategory.from_json({
        "id": "xcode",
        "name": "Xcode DerivedData",
        "risk": "high",
        "items": 4,
        "size_bytes": 5000000000,
        "paths": ["/Users/test/Library/Developer/Xcode/DerivedData"],
    })
    assert cat_json.id == "xcode"
    assert cat_json.risk == "high"
    assert cat_json.selected is False  # high risk defaults to unselected


def test_clean_scan_result_and_progress():
    """Verify CleanScanResult, CleanProgress, and CleanResult dataclasses."""
    scan_data = {
        "type": "clean_scan",
        "categories": [
            {
                "id": "logs",
                "name": "User Logs",
                "risk": "safe",
                "items": 5,
                "size_bytes": 1000,
                "paths": ["/log/1"],
            }
        ],
        "total_bytes": 1000,
    }
    scan = CleanScanResult.from_json(scan_data)
    assert scan.type == "clean_scan"
    assert len(scan.categories) == 1
    assert scan.total_bytes == 1000

    prog = CleanProgress.from_json({
        "current_item": "Safari Cache",
        "done": 3,
        "total": 10,
        "freed_bytes": 50000,
    })
    assert prog.done == 3
    assert prog.total == 10

    res = CleanResult.from_json({
        "freed_bytes": 50000,
        "errors": ["Failed to remove /locked/file"],
    })
    assert res.freed_bytes == 50000
    assert len(res.errors) == 1


def test_app_info_and_remnants_deserialization():
    """Verify AppInfo and AppRemnant deserialization and direct instantiation."""
    app = AppInfo(name="DemoApp", bundle_id="com.example.demo", version="1.0", size_bytes=10000000)
    assert app.name == "DemoApp"
    assert app.bundle_id == "com.example.demo"
    assert app.version == "1.0"
    assert app.size_bytes == 10000000
    assert app.remnants == []

    app_data = {
        "name": "TestApp",
        "bundle_id": "com.test.app",
        "version": "2.1",
        "size_bytes": 20000000,
        "path": "/Applications/TestApp.app",
        "icon_path": "/path/to/icon.png",
        "remnants": [
            {
                "path": "/Users/test/Library/Caches/com.test.app",
                "size_bytes": 500000,
                "category": "caches",
            }
        ],
    }
    app2 = AppInfo.from_json(app_data)
    assert app2.name == "TestApp"
    assert len(app2.remnants) == 1
    assert app2.remnants[0].path == "/Users/test/Library/Caches/com.test.app"
    assert app2.remnants[0].category == "caches"


def test_uninstall_preview():
    """Verify UninstallPreview deserialization."""
    preview_data = {
        "app": {
            "name": "TestApp",
            "bundle_id": "com.test.app",
            "version": "1.0",
            "size_bytes": 100000,
        },
        "remnants": [
            {"path": "/remnant1", "size_bytes": 2000, "category": "preferences"}
        ],
        "total_bytes": 102000,
    }
    preview = UninstallPreview.from_json(preview_data)
    assert preview.app.name == "TestApp"
    assert len(preview.remnants) == 1
    assert preview.total_bytes == 102000


def test_bridge_version():
    """Verify BridgeVersion deserialization."""
    v = BridgeVersion.from_json({"name": "mole-bridge", "version": "1.0.0"})
    assert v.name == "mole-bridge"
    assert v.version == "1.0.0"


def test_invalid_and_corrupt_inputs_resilience():
    """Verify all schemas handle None, non-dict, or corrupted types without throwing exceptions."""
    snap = StatusSnapshot.from_json(None)
    assert snap.ts == 0
    assert snap.cpu.usage == 0.0
    assert snap.memory.total_gb == 0.0

    snap_str = StatusSnapshot.from_json("invalid string")
    assert snap_str.cpu.usage == 0.0

    snap_corrupt = StatusSnapshot.from_json({
        "cpu": "not a dict",
        "memory": 12345,
        "disk": "not a list",
        "network": None,
        "top_processes": [None, "invalid", {"pid": "bad_pid", "name": 123}],
    })
    assert snap_corrupt.cpu.usage == 0.0
    assert snap_corrupt.memory.total_gb == 0.0
    assert snap_corrupt.disk == []
    assert snap_corrupt.network.rx_bps == 0
    assert len(snap_corrupt.top_processes) == 1
    assert snap_corrupt.top_processes[0].pid == 0
    assert snap_corrupt.top_processes[0].name == "123"

    tree = AnalyzeTree.from_json(None)
    assert tree.root == ""
    assert tree.nodes == []

    node = AnalyzeNode.from_json("not dict")
    assert node.path == ""
    assert node.bytes == 0

    cat = CleanCategory.from_json(None)
    assert cat.id == ""

    app = AppInfo.from_json(None)
    assert app.name == ""


def test_round_trip_serialization():
    """Verify to_dict returns serializable dictionaries."""
    snap = StatusSnapshot(
        ts=123456,
        cpu=CpuInfo(usage=10.5, cores=4, model="M1"),
        memory=MemInfo(used_gb=4.0, total_gb=8.0, pressure="nominal"),
        disk=[DiskInfo(mount="/", used_gb=100.0, total_gb=500.0)],
        network=NetworkInfo(rx_bps=1000, tx_bps=500, interface="en0"),
        gpu=GpuInfo(usage=1.0, model="Apple M1"),
        battery=BatteryInfo(pct=95, charging=True, health="normal"),
        top_processes=[ProcessInfo(pid=100, name="dock", cpu_pct=2.5, mem_mb=80.0)],
    )
    d = snap.to_dict()
    assert d["type"] == "status"
    assert d["ts"] == 123456
    assert d["cpu"]["usage"] == 10.5
    assert d["disk"][0]["mount"] == "/"
    assert d["gpu"]["usage"] == 1.0
    assert d["battery"]["pct"] == 95

    # Re-deserialize from generated dict
    snap2 = StatusSnapshot.from_json(d)
    assert snap2.ts == snap.ts
    assert snap2.cpu.usage == snap.cpu.usage
    assert snap2.battery.pct == 95


def test_clean_item_size_approximate_default_and_round_trip():
    """Verify CleanItem defaults size_approximate to False and round-trips True."""
    default_item = CleanItem.from_json({"id": "c1", "path": "/tmp/c1", "size_known": True, "size_bytes": 10})
    assert default_item.size_approximate is False
    assert default_item.to_dict()["size_approximate"] is False

    approx_item = CleanItem.from_json({
        "id": "c2",
        "path": "/tmp/c2",
        "size_known": True,
        "size_approximate": True,
        "size_bytes": 2048,
        "eligibility": "kept",
        "reason_code": "too_many_files",
    })
    assert approx_item.size_approximate is True
    assert approx_item.to_dict()["size_approximate"] is True
    assert CleanItem.from_json(approx_item.to_dict()).size_approximate is True
