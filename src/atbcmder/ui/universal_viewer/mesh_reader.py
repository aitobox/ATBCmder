"""3D models through the optional package ``trimesh``: numbers and the edges to draw. Qt-free."""
from __future__ import annotations

import json
import os
import re
import struct
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Callable

from atbcmder.core.i18n import tr

from .optional_package import require
from .structured_panel import ViewerFileError

if TYPE_CHECKING:
    import numpy as np

#: Edges that are drawn; of denser models, the sharp ones are preferred.
MAX_EDGES = 60_000
#: Larger models are drawn roughly first.
QUICK_FACES = 50_000
#: Parts of a scene; a part can appear many times.
MAX_PARTS = 20_000
MAX_SIDE_FILE = 200 * 1024 * 1024
MAX_NAMES = 100
_SHARP_ANGLE = 0.35  # radians, about 20 degrees
_MATERIAL = re.compile(rb"^\s*usemtl\s+(.+?)\s*$", re.MULTILINE)


@dataclass
class MeshInfo:
    """What the panel shows; lengths are in the file's own unit."""

    vertices: int = 0
    faces: int = 0
    parts: int = 0
    size: tuple[float, float, float] = (0.0, 0.0, 0.0)
    area: float = 0.0
    #: ``None`` unless every part encloses a space.
    volume: float | None = None
    #: ``None`` until it is known.
    watertight: bool | None = None
    materials: list[str] = field(default_factory=list)
    nodes: list[str] = field(default_factory=list)
    #: Start and end points of the drawn edges, (n, 2, 3), centred, with a radius of 1.
    edges: Any = None
    simplified: bool = False


def _side_files(folder: str) -> Any:
    """Gives ``trimesh`` the files next to a model, and no others."""
    resolvers = require("trimesh.resolvers", "trimesh")

    class SideFiles(resolvers.Resolver):  # type: ignore[name-defined, misc]
        def __init__(self) -> None:
            self.root = os.path.realpath(folder)

        def get(self, key: str) -> bytes:
            path = os.path.realpath(os.path.join(self.root, str(key)))
            if os.path.commonpath((self.root, path)) != self.root or not os.path.isfile(path):
                raise FileNotFoundError(key)
            if os.path.getsize(path) > MAX_SIDE_FILE:
                raise ValueError(tr("This file is too large to preview."))
            with open(path, "rb") as stream:
                return stream.read()

        def write(self, name: str, data: Any) -> None:
            raise PermissionError(name)

        def namespaced(self, namespace: str) -> Any:
            return self

        def keys(self) -> list[str]:
            return []

    return SideFiles()


def read_mesh(
    path: str, check: Callable[[], None], on_first: Callable[[MeshInfo], None] = lambda _info: None,
) -> MeshInfo:
    """Load the model at *path*; raises :class:`ViewerFileError` or ``MissingPackageError``.

    *on_first* receives a rough drawing and the size before the edges of large models are sorted out.
    """
    import numpy as np

    trimesh = require("trimesh")
    kind = os.path.splitext(path)[1].lower()[1:]
    info = MeshInfo()
    try:
        if kind in ("glb", "gltf"):
            _read_gltf_names(path, info)
        elif kind == "obj":
            _read_obj_names(path, info)
        options = {"skip_materials": True} if kind in ("glb", "gltf", "obj") else {}
        with open(path, "rb") as stream:
            loaded = trimesh.load(stream, file_type=kind, resolver=_side_files(os.path.dirname(path)),
                                  process=False, **options)
        check()
        parts = list(_parts(trimesh, loaded))
        if not parts:
            raise ViewerFileError(tr("The file is damaged or incomplete."))
        if sum(len(getattr(part, "faces", ())) for part, _transform in parts) > QUICK_FACES:
            on_first(_first_look(parts, info))
            check()
        _merge_corners(parts, check)
        _measure(parts, info, check)
        info.edges = _centred(_collect_edges(parts, info, check))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError, OverflowError, MemoryError,
            NotImplementedError, struct.error, RecursionError, ImportError, AssertionError,
            np.linalg.LinAlgError) as exc:  # the library reports damage in many ways
        raise ViewerFileError(tr("The file is damaged or incomplete.") + f" ({type(exc).__name__})") from exc
    return info


def _parts(trimesh: Any, loaded: Any) -> Any:
    """Every mesh with its place in the scene."""
    if not isinstance(loaded, trimesh.Scene):
        if len(getattr(loaded, "vertices", ())):
            yield loaded, None
        return
    for number, node in enumerate(loaded.graph.nodes_geometry):
        if number >= MAX_PARTS:
            return
        transform, name = loaded.graph[node]
        part = loaded.geometry.get(name)
        if part is not None and len(getattr(part, "vertices", ())):
            yield part, transform


def _first_look(parts: list[tuple[Any, Any]], info: MeshInfo) -> MeshInfo:
    """One side of evenly chosen triangles."""
    import numpy as np

    every = max(1, sum(len(getattr(part, "faces", ())) for part, _transform in parts) // (MAX_EDGES // 2))
    lines = [_points(part, transform)[np.asarray(part.faces)[::every, :2]]
             for part, transform in parts if len(getattr(part, "faces", ()))]
    edges = np.concatenate(lines)
    size = edges.reshape(-1, 3).max(axis=0) - edges.reshape(-1, 3).min(axis=0)
    return replace(info, faces=sum(len(getattr(part, "faces", ())) for part, _transform in parts), parts=len(parts),
                   size=tuple(float(length) for length in size), edges=_centred(edges), simplified=True)


def _merge_corners(parts: list[tuple[Any, Any]], check: Callable[[], None]) -> None:
    """Join the corners that triangles share; STL files store each triangle on its own."""
    for part in {id(part): part for part, _transform in parts}.values():
        check()
        if len(getattr(part, "faces", ())):
            part.merge_vertices(merge_tex=True, merge_norm=True)


def _points(part: Any, transform: Any) -> "np.ndarray":
    import numpy as np

    points = np.asarray(part.vertices, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("not a 3D model")
    return points if transform is None else points @ transform[:3, :3].T + transform[:3, 3]


def _measure(parts: list[tuple[Any, Any]], info: MeshInfo, check: Callable[[], None]) -> None:
    import numpy as np

    low, high = np.full(3, np.inf), np.full(3, -np.inf)
    volume, watertight = 0.0, True
    closed: dict[int, bool] = {}
    for part, transform in parts:
        check()
        points = _points(part, transform)
        low, high = np.minimum(low, np.nanmin(points, axis=0)), np.maximum(high, np.nanmax(points, axis=0))
        info.vertices += len(points)
        faces = getattr(part, "faces", None)
        if faces is None or not len(faces):
            watertight = False
            continue
        info.faces += len(faces)
        corners = points[faces]
        normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
        info.area += float(np.linalg.norm(normals, axis=1).sum()) / 2
        volume += abs(float(np.einsum("ij,ij->", corners[:, 0], normals))) / 6
        if id(part) not in closed:
            closed[id(part)] = bool(part.is_watertight)
        watertight = watertight and closed[id(part)]
    if not np.isfinite([*low, *high]).all():
        raise ValueError("not a 3D model")
    info.parts = len(parts)
    info.size = tuple(float(length) for length in high - low)  # type: ignore[assignment]
    info.watertight = watertight
    info.volume = volume if watertight else None


def _part_edges(part: Any, limit: int) -> tuple["np.ndarray", bool]:
    """Vertex numbers of the edges to draw, and whether some are missing."""
    import numpy as np

    if getattr(part, "faces", None) is None:  # points or lines only
        pairs = getattr(part, "vertex_nodes", None)
        return (np.empty((0, 2), int) if pairs is None else np.asarray(pairs)[:limit]), False
    edges = np.asarray(part.edges_unique)
    if len(edges) <= limit:
        return edges, False
    sharp = np.asarray(part.face_adjacency_edges)[np.asarray(part.face_adjacency_angles) > _SHARP_ANGLE]
    chosen = [_thinned(sharp, limit * 2 // 3)]
    chosen.append(_thinned(edges, limit - len(chosen[0])))
    return np.concatenate(chosen), True


def _thinned(edges: "np.ndarray", limit: int) -> "np.ndarray":
    return edges if len(edges) <= limit else edges[:: -(-len(edges) // max(1, limit))]


def _collect_edges(parts: list[tuple[Any, Any]], info: MeshInfo, check: Callable[[], None]) -> "np.ndarray":
    import numpy as np

    total = sum(len(getattr(part, "faces", ())) or 1 for part, _transform in parts)
    lines = []
    for part, transform in parts:
        check()
        share = max(24, int(MAX_EDGES * (len(getattr(part, "faces", ())) or 1) / total))
        edges, simplified = _part_edges(part, share)
        info.simplified |= simplified
        lines.append(_points(part, transform)[edges])
    found = np.concatenate(lines)
    if len(found) > MAX_EDGES:
        found, info.simplified = _thinned(found, MAX_EDGES), True
    return found


def _centred(edges: "np.ndarray") -> "np.ndarray":
    import numpy as np

    if not len(edges):
        return edges
    ends = edges.reshape(-1, 3)
    middle = (ends.min(axis=0) + ends.max(axis=0)) / 2
    radius = float(np.linalg.norm(ends - middle, axis=1).max()) or 1.0
    return (edges - middle) / radius


def _read_gltf_names(path: str, info: MeshInfo) -> None:
    with open(path, "rb") as stream:
        if path.lower().endswith(".glb"):
            magic, _version, _total, length, chunk = struct.unpack("<4sIII4s", stream.read(20))
            if magic != b"glTF" or chunk != b"JSON":
                raise ValueError("not a glTF file")
            data = stream.read(length)
        else:
            data = stream.read()
    document = json.loads(data)
    for name, target in (("materials", info.materials), ("nodes", info.nodes)):
        found = document.get(name) or []
        target += [str(item.get("name") or number) for number, item in enumerate(found) if isinstance(item, dict)]


def _read_obj_names(path: str, info: MeshInfo) -> None:
    with open(path, "rb") as stream:
        names = dict.fromkeys(_MATERIAL.findall(stream.read()))
    info.materials = [name.decode("utf-8", "replace") for name in names]
