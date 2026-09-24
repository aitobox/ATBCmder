"""Dataclass schemas for ATBSys system tools and bridge communication.

Provides strongly typed data structures for all JSON payloads exchanged
between atbsys bridge and ATBCmder.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _safe_float(val: Any, default: float = 0.0) -> float:
    """Safely convert value to float, fallback to default."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    """Safely convert value to integer while preserving full 64-bit precision."""
    if val is None:
        return default
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return val
    try:
        return int(val)
    except (ValueError, TypeError):
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return default


def _safe_str(val: Any, default: str = "") -> str:
    """Safely convert value to string, fallback to default."""
    if val is None:
        return default
    return str(val)


def _safe_bool(val: Any, default: bool = False) -> bool:
    """Safely convert value to boolean, fallback to default."""
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.strip().lower() in ("true", "1", "yes")
    return default


def _safe_dict(val: Any) -> dict[str, Any] | None:
    """Return dictionary if val is dict, else None."""
    if isinstance(val, dict):
        return val
    return None


def _safe_list(val: Any) -> list[Any]:
    """Return list if val is list, else empty list."""
    if isinstance(val, list):
        return val
    return []


def format_bytes(bytes_count: int) -> str:
    """Format bytes count into human readable string (e.g., '12.5 MB')."""
    if bytes_count < 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    size = float(bytes_count)
    for unit in units[:-1]:
        if size < 1024.0:
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} {units[-1]}"


@dataclass
class CpuInfo:
    """CPU usage and processor model info."""

    usage: float = 0.0
    cores: int = 0
    model: str = ""

    @classmethod
    def from_json(cls, data: Any) -> CpuInfo:
        d = _safe_dict(data) or {}
        return cls(
            usage=_safe_float(d.get("usage")),
            cores=_safe_int(d.get("cores")),
            model=_safe_str(d.get("model")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "usage": self.usage,
            "cores": self.cores,
            "model": self.model,
        }


@dataclass
class MemInfo:
    """RAM usage statistics and memory pressure."""

    used_gb: float = 0.0
    total_gb: float = 0.0
    pressure: str = "nominal"

    @property
    def percent(self) -> float:
        """Calculate memory usage percentage [0.0 - 100.0]."""
        if self.total_gb <= 0.0:
            return 0.0
        return min(100.0, max(0.0, (self.used_gb / self.total_gb) * 100.0))

    @classmethod
    def from_json(cls, data: Any) -> MemInfo:
        d = _safe_dict(data) or {}
        return cls(
            used_gb=_safe_float(d.get("used_gb")),
            total_gb=_safe_float(d.get("total_gb")),
            pressure=_safe_str(d.get("pressure"), "nominal"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "used_gb": self.used_gb,
            "total_gb": self.total_gb,
            "pressure": self.pressure,
        }


@dataclass
class DiskInfo:
    """Mounted filesystem partition usage."""

    mount: str = ""
    used_gb: float = 0.0
    total_gb: float = 0.0

    @property
    def percent(self) -> float:
        """Calculate disk usage percentage [0.0 - 100.0]."""
        if self.total_gb <= 0.0:
            return 0.0
        return min(100.0, max(0.0, (self.used_gb / self.total_gb) * 100.0))

    @classmethod
    def from_json(cls, data: Any) -> DiskInfo:
        d = _safe_dict(data) or {}
        return cls(
            mount=_safe_str(d.get("mount")),
            used_gb=_safe_float(d.get("used_gb")),
            total_gb=_safe_float(d.get("total_gb")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "mount": self.mount,
            "used_gb": self.used_gb,
            "total_gb": self.total_gb,
        }


@dataclass
class NetworkInfo:
    """Network throughput rates and primary interface."""

    rx_bps: int = 0
    tx_bps: int = 0
    interface: str = ""

    @classmethod
    def from_json(cls, data: Any) -> NetworkInfo:
        d = _safe_dict(data) or {}
        return cls(
            rx_bps=_safe_int(d.get("rx_bps")),
            tx_bps=_safe_int(d.get("tx_bps")),
            interface=_safe_str(d.get("interface")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "rx_bps": self.rx_bps,
            "tx_bps": self.tx_bps,
            "interface": self.interface,
        }


@dataclass
class GpuInfo:
    """GPU usage and model."""

    usage: float = 0.0
    model: str = ""

    @classmethod
    def from_json(cls, data: Any) -> GpuInfo | None:
        d = _safe_dict(data)
        if d is None:
            return None
        return cls(
            usage=_safe_float(d.get("usage")),
            model=_safe_str(d.get("model")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "usage": self.usage,
            "model": self.model,
        }


@dataclass
class BatteryInfo:
    """Battery state, charge percentage and health."""

    pct: int = 0
    charging: bool = False
    health: str = "normal"

    @classmethod
    def from_json(cls, data: Any) -> BatteryInfo | None:
        d = _safe_dict(data)
        if d is None:
            return None
        return cls(
            pct=_safe_int(d.get("pct")),
            charging=_safe_bool(d.get("charging")),
            health=_safe_str(d.get("health"), "normal"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "pct": self.pct,
            "charging": self.charging,
            "health": self.health,
        }


@dataclass
class ProcessInfo:
    """Process details for resource consumers."""

    pid: int = 0
    name: str = ""
    cpu_pct: float = 0.0
    mem_mb: float = 0.0

    @classmethod
    def from_json(cls, data: Any) -> ProcessInfo:
        d = _safe_dict(data) or {}
        return cls(
            pid=_safe_int(d.get("pid")),
            name=_safe_str(d.get("name")),
            cpu_pct=_safe_float(d.get("cpu_pct")),
            mem_mb=_safe_float(d.get("mem_mb")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "name": self.name,
            "cpu_pct": self.cpu_pct,
            "mem_mb": self.mem_mb,
        }


@dataclass
class StatusSnapshot:
    """Complete live system state snapshot."""

    type: str = "status"
    ts: int = 0
    cpu: CpuInfo = field(default_factory=CpuInfo)
    memory: MemInfo = field(default_factory=MemInfo)
    disk: list[DiskInfo] = field(default_factory=list)
    network: NetworkInfo = field(default_factory=NetworkInfo)
    gpu: GpuInfo | None = None
    battery: BatteryInfo | None = None
    top_processes: list[ProcessInfo] = field(default_factory=list)

    @classmethod
    def from_json(cls, data: Any) -> StatusSnapshot:
        d = _safe_dict(data) or {}

        disk_items: list[DiskInfo] = []
        for item in _safe_list(d.get("disk")):
            if isinstance(item, dict):
                disk_items.append(DiskInfo.from_json(item))

        proc_items: list[ProcessInfo] = []
        for item in _safe_list(d.get("top_processes")):
            if isinstance(item, dict):
                proc_items.append(ProcessInfo.from_json(item))

        gpu_raw = d.get("gpu")
        gpu_info = GpuInfo.from_json(gpu_raw) if gpu_raw is not None else None

        batt_raw = d.get("battery")
        batt_info = BatteryInfo.from_json(batt_raw) if batt_raw is not None else None

        return cls(
            type=_safe_str(d.get("type"), "status"),
            ts=_safe_int(d.get("ts")),
            cpu=CpuInfo.from_json(d.get("cpu")),
            memory=MemInfo.from_json(d.get("memory")),
            disk=disk_items,
            network=NetworkInfo.from_json(d.get("network")),
            gpu=gpu_info,
            battery=batt_info,
            top_processes=proc_items,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "ts": self.ts,
            "cpu": self.cpu.to_dict(),
            "memory": self.memory.to_dict(),
            "disk": [x.to_dict() for x in self.disk],
            "network": self.network.to_dict(),
            "gpu": self.gpu.to_dict() if self.gpu else None,
            "battery": self.battery.to_dict() if self.battery else None,
            "top_processes": [p.to_dict() for p in self.top_processes],
        }


@dataclass
class AnalyzeNode:
    """Directory tree node representing file or folder size."""

    path: str = ""
    bytes: int = 0
    is_file: bool = False
    children: list[AnalyzeNode] = field(default_factory=list)

    @property
    def human_size(self) -> str:
        """Formatted size string."""
        return format_bytes(self.bytes)

    @classmethod
    def from_json(cls, data: Any) -> AnalyzeNode:
        d = _safe_dict(data) or {}
        child_nodes: list[AnalyzeNode] = []
        for c in _safe_list(d.get("children")):
            if isinstance(c, dict):
                child_nodes.append(cls.from_json(c))
        return cls(
            path=_safe_str(d.get("path")),
            bytes=_safe_int(d.get("bytes")),
            is_file=_safe_bool(d.get("is_file")),
            children=child_nodes,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "bytes": self.bytes,
            "is_file": self.is_file,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class AnalyzeTree:
    """Complete disk analysis result with root node and insights."""

    type: str = "analyze"
    root: str = ""
    total_bytes: int = 0
    nodes: list[AnalyzeNode] = field(default_factory=list)
    insights: list[str] = field(default_factory=list)

    @property
    def human_size(self) -> str:
        """Formatted total size string."""
        return format_bytes(self.total_bytes)

    @classmethod
    def from_json(cls, data: Any) -> AnalyzeTree:
        d = _safe_dict(data) or {}
        nodes: list[AnalyzeNode] = []
        for n in _safe_list(d.get("nodes")):
            if isinstance(n, dict):
                nodes.append(AnalyzeNode.from_json(n))
        insights = [_safe_str(x) for x in _safe_list(d.get("insights")) if x is not None]
        return cls(
            type=_safe_str(d.get("type"), "analyze"),
            root=_safe_str(d.get("root")),
            total_bytes=_safe_int(d.get("total_bytes")),
            nodes=nodes,
            insights=insights,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "root": self.root,
            "total_bytes": self.total_bytes,
            "nodes": [n.to_dict() for n in self.nodes],
            "insights": list(self.insights),
        }


@dataclass
class CleanCategory:
    """Cleanable system category with risk level and estimated size."""

    id: str = ""
    name: str = ""
    risk: str = "safe"
    items: int = 0
    size_bytes: int = 0
    paths: list[str] = field(default_factory=list)
    description: str = ""
    selected: bool = True

    @property
    def human_size(self) -> str:
        """Formatted reclaimable size."""
        return format_bytes(self.size_bytes)

    @classmethod
    def from_json(cls, data: Any) -> CleanCategory:
        d = _safe_dict(data) or {}
        risk = _safe_str(d.get("risk"), "safe")
        selected_default = risk != "high"
        selected = (
            _safe_bool(d.get("selected"), selected_default)
            if "selected" in d
            else selected_default
        )
        paths = [_safe_str(p) for p in _safe_list(d.get("paths")) if p is not None]
        return cls(
            id=_safe_str(d.get("id")),
            name=_safe_str(d.get("name")),
            risk=risk,
            items=_safe_int(d.get("items")),
            size_bytes=_safe_int(d.get("size_bytes")),
            paths=paths,
            description=_safe_str(d.get("description")),
            selected=selected,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "risk": self.risk,
            "items": self.items,
            "size_bytes": self.size_bytes,
            "paths": list(self.paths),
            "description": self.description,
            "selected": self.selected,
        }


@dataclass
class CleanScanResult:
    """Result of dry-run scan across cleanable categories."""

    type: str = "clean_scan"
    categories: list[CleanCategory] = field(default_factory=list)
    total_bytes: int = 0

    @property
    def human_size(self) -> str:
        """Formatted total reclaimable size."""
        return format_bytes(self.total_bytes)

    @classmethod
    def from_json(cls, data: Any) -> CleanScanResult:
        d = _safe_dict(data) or {}
        cats: list[CleanCategory] = []
        for c in _safe_list(d.get("categories")):
            if isinstance(c, dict):
                cats.append(CleanCategory.from_json(c))
        return cls(
            type=_safe_str(d.get("type"), "clean_scan"),
            categories=cats,
            total_bytes=_safe_int(d.get("total_bytes")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "categories": [c.to_dict() for c in self.categories],
            "total_bytes": self.total_bytes,
        }


@dataclass
class CleanProgress:
    """Progress event emitted during cleaning execution."""

    type: str = "clean_progress"
    current_item: str = ""
    done: int = 0
    total: int = 0
    freed_bytes: int = 0

    @classmethod
    def from_json(cls, data: Any) -> CleanProgress:
        d = _safe_dict(data) or {}
        return cls(
            type=_safe_str(d.get("type"), "clean_progress"),
            current_item=_safe_str(d.get("current_item")),
            done=_safe_int(d.get("done")),
            total=_safe_int(d.get("total")),
            freed_bytes=_safe_int(d.get("freed_bytes")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "current_item": self.current_item,
            "done": self.done,
            "total": self.total,
            "freed_bytes": self.freed_bytes,
        }


@dataclass
class CleanResult:
    """Final result emitted upon clean execution completion."""

    type: str = "clean_done"
    freed_bytes: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def human_freed(self) -> str:
        """Formatted freed bytes string."""
        return format_bytes(self.freed_bytes)

    @property
    def human_size(self) -> str:
        """Formatted freed bytes string alias (human_freed)."""
        return self.human_freed

    @classmethod
    def from_json(cls, data: Any) -> CleanResult:
        d = _safe_dict(data) or {}
        errors = [_safe_str(e) for e in _safe_list(d.get("errors")) if e is not None]
        return cls(
            type=_safe_str(d.get("type"), "clean_done"),
            freed_bytes=_safe_int(d.get("freed_bytes")),
            errors=errors,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "freed_bytes": self.freed_bytes,
            "errors": list(self.errors),
        }


@dataclass
class AppRemnant:
    """Associated remnant file or directory for an application."""

    path: str = ""
    size_bytes: int = 0
    category: str = ""

    @property
    def human_size(self) -> str:
        """Formatted remnant size."""
        return format_bytes(self.size_bytes)

    @classmethod
    def from_json(cls, data: Any) -> AppRemnant:
        d = _safe_dict(data) or {}
        return cls(
            path=_safe_str(d.get("path")),
            size_bytes=_safe_int(d.get("size_bytes")),
            category=_safe_str(d.get("category")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "size_bytes": self.size_bytes,
            "category": self.category,
        }


@dataclass
class AppInfo:
    """Installed macOS application details and remnants."""

    name: str = ""
    bundle_id: str = ""
    version: str = ""
    size_bytes: int = 0
    path: str = ""
    icon_path: str = ""
    install_date: str = ""  # "YYYY-MM-DD" or "" when unavailable
    remnants: list[AppRemnant] = field(default_factory=list)

    @property
    def human_size(self) -> str:
        """Formatted app size."""
        return format_bytes(self.size_bytes)

    @classmethod
    def from_json(cls, data: Any) -> AppInfo:
        d = _safe_dict(data) or {}
        remnants: list[AppRemnant] = []
        for r in _safe_list(d.get("remnants")):
            if isinstance(r, dict):
                remnants.append(AppRemnant.from_json(r))
        return cls(
            name=_safe_str(d.get("name")),
            bundle_id=_safe_str(d.get("bundle_id")),
            version=_safe_str(d.get("version")),
            size_bytes=_safe_int(d.get("size_bytes")),
            path=_safe_str(d.get("path")),
            icon_path=_safe_str(d.get("icon_path")),
            install_date=_safe_str(d.get("install_date")),
            remnants=remnants,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "bundle_id": self.bundle_id,
            "version": self.version,
            "size_bytes": self.size_bytes,
            "path": self.path,
            "icon_path": self.icon_path,
            "install_date": self.install_date,
            "remnants": [r.to_dict() for r in self.remnants],
        }


@dataclass
class UninstallPreview:
    """Dry-run preview for uninstalling an application."""

    app: AppInfo = field(default_factory=AppInfo)
    remnants: list[AppRemnant] = field(default_factory=list)
    total_bytes: int = 0

    @property
    def human_size(self) -> str:
        """Formatted total footprint size."""
        return format_bytes(self.total_bytes)

    @classmethod
    def from_json(cls, data: Any) -> UninstallPreview:
        d = _safe_dict(data) or {}
        remnants: list[AppRemnant] = []
        for r in _safe_list(d.get("remnants")):
            if isinstance(r, dict):
                remnants.append(AppRemnant.from_json(r))
        return cls(
            app=AppInfo.from_json(d.get("app")),
            remnants=remnants,
            total_bytes=_safe_int(d.get("total_bytes")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "app": self.app.to_dict(),
            "remnants": [r.to_dict() for r in self.remnants],
            "total_bytes": self.total_bytes,
        }


@dataclass
class BridgeVersion:
    """Bridge binary version and metadata."""

    name: str = ""
    version: str = ""

    @classmethod
    def from_json(cls, data: Any) -> BridgeVersion:
        d = _safe_dict(data) or {}
        return cls(
            name=_safe_str(d.get("name")),
            version=_safe_str(d.get("version")),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
        }
