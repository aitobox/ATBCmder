"""Read GeoJSON, GPX and KML into lines, areas and points with their statistics."""
from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from atbcmder.core.i18n import tr
from atbcmder.utils import fast_json

from .panel_job import JobContext
from .structured_panel import ViewerFileError

#: Longitude, latitude and elevation in metres.
Point = tuple[float, float, Optional[float]]
MAX_POINTS = 3_000_000
MAX_DEPTH = 32
_EARTH_RADIUS_M = 6_371_008.8


@dataclass
class GeoFeature:
    """``kind`` is point, line or area; areas hold one segment per ring."""

    name: str
    kind: str
    segments: list[list[Point]] = field(default_factory=list)
    times: list[str] = field(default_factory=list)
    details: str = ""
    #: Metres along the lines, or around the outer ring of an area.
    length: float = 0.0

    @property
    def point_count(self) -> int:
        return sum(map(len, self.segments))

    def measure(self) -> float:
        if self.kind == "point":
            return 0.0
        segments = self.segments[:1] if self.kind == "area" else self.segments
        return sum(haversine_length(segment) for segment in segments)


@dataclass
class GeoDocument:
    features: list[GeoFeature]
    title: str = ""
    #: False when the coordinates are not degrees, e.g. in a projected system.
    geographic: bool = True
    bounds: Optional[tuple[float, float, float, float]] = None
    distance: float = 0.0
    elevation: Optional[tuple[float, float, float]] = None
    points: int = 0
    segments: int = 0
    started: str = ""
    finished: str = ""


def haversine_length(points: list[Point]) -> float:
    """Length of a line on a sphere, in metres."""
    total = 0.0
    sin, cos, asin, sqrt, radians = math.sin, math.cos, math.asin, math.sqrt, math.radians
    previous: Optional[tuple[float, float, float]] = None
    for longitude, latitude, _elevation in points:
        lon, lat = radians(longitude), radians(latitude)
        cos_lat = cos(lat)
        if previous is not None:
            half = sin((lat - previous[1]) / 2) ** 2 + cos_lat * previous[2] * sin((lon - previous[0]) / 2) ** 2
            total += 2 * asin(min(1.0, sqrt(half)))
        previous = (lon, lat, cos_lat)
    return total * _EARTH_RADIUS_M


def read_geo(data: bytes, extension: str, ctx: Optional[JobContext] = None) -> GeoDocument:
    """Parse *data*; raises :class:`ViewerFileError`."""
    reader = {".gpx": _read_gpx, ".kml": _read_kml}.get(extension, _read_geojson)
    try:
        document = reader(data, ctx)
    except ViewerFileError:
        raise
    except (ValueError, SyntaxError, RecursionError) as exc:  # ParseError is a SyntaxError
        raise ViewerFileError(tr("This file contains no readable map data.") + f" ({exc})") from exc
    _summarize(document, ctx)
    return document


def _summarize(document: GeoDocument, ctx: Optional[JobContext]) -> None:
    west = south = math.inf
    east = north = -math.inf
    low, high, gain, has_elevation = math.inf, -math.inf, 0.0, False
    for feature in document.features:
        for segment in feature.segments:
            if ctx is not None:
                ctx.check()
            if not segment:
                continue
            document.segments += feature.kind != "point"
            document.points += len(segment)
            west = min(west, min(p[0] for p in segment))
            east = max(east, max(p[0] for p in segment))
            south = min(south, min(p[1] for p in segment))
            north = max(north, max(p[1] for p in segment))
            last: Optional[float] = None
            for _lon, _lat, elevation in segment:
                if elevation is None:
                    continue
                has_elevation = True
                low, high = min(low, elevation), max(high, elevation)
                if last is not None and elevation > last and feature.kind == "line":
                    gain += elevation - last
                last = elevation
    if document.points:
        document.bounds = (west, south, east, north)
        document.geographic = -360 <= west and east <= 360 and -90 <= south and north <= 90
    if has_elevation:
        document.elevation = (low, high, gain)
    if document.geographic:
        for feature in document.features:
            feature.length = feature.measure()
        document.distance = sum(f.length for f in document.features if f.kind == "line")
    times = [t for feature in document.features for t in feature.times if t]
    if times:
        document.started, document.finished = min(times), max(times)


def _point(longitude: Any, latitude: Any, elevation: Any = None) -> Optional[Point]:
    try:
        lon, lat = float(longitude), float(latitude)
        height = None if elevation in (None, "") else float(elevation)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    return (lon, lat, height if height is not None and math.isfinite(height) else None)


# -- GeoJSON ---------------------------------------------------------------


def _read_geojson(data: bytes, ctx: Optional[JobContext]) -> GeoDocument:
    root = fast_json.loads(data.removeprefix(b"\xef\xbb\xbf"))
    if not isinstance(root, dict) or "type" not in root:
        raise ViewerFileError(tr("This file contains no readable map data."))
    members = root.get("features") if root["type"] == "FeatureCollection" else [root]
    document = GeoDocument([], title=str(root.get("name") or ""))
    budget = [MAX_POINTS]
    for number, member in enumerate(members if isinstance(members, list) else [], 1):
        if ctx is not None and number % 200 == 0:
            ctx.check()
        if not isinstance(member, dict):
            continue
        is_feature = member.get("type") == "Feature"
        geometry = member.get("geometry") if is_feature else member
        properties = member.get("properties") if is_feature else None
        properties = properties if isinstance(properties, dict) else {}
        name = next((str(properties[key]) for key in ("name", "Name", "NAME", "title", "id") if properties.get(key)),
                    str(member.get("id") or f"#{number}"))
        details = ", ".join(f"{key}: {value}" for key, value in list(properties.items())[:20])
        for kind, segments in _geometries(geometry, budget, 0):
            document.features.append(GeoFeature(name, kind, segments, details=details[:500]))
    return document


def _geometries(geometry: Any, budget: list[int], depth: int) -> Iterable[tuple[str, list[list[Point]]]]:
    if not isinstance(geometry, dict) or depth > MAX_DEPTH:
        return
    kind, coordinates = geometry.get("type"), geometry.get("coordinates")
    if kind == "GeometryCollection":
        for child in geometry.get("geometries") or []:
            yield from _geometries(child, budget, depth + 1)
    elif not isinstance(coordinates, list):
        return
    elif kind == "Point":
        yield "point", [_positions([coordinates], budget)]
    elif kind == "MultiPoint":
        yield "point", [_positions(coordinates, budget)]
    elif kind == "LineString":
        yield "line", [_positions(coordinates, budget)]
    elif kind == "MultiLineString":
        yield "line", [_positions(line, budget) for line in coordinates]
    elif kind == "Polygon":
        yield "area", [_positions(ring, budget) for ring in coordinates]
    elif kind == "MultiPolygon":
        for polygon in coordinates:
            if isinstance(polygon, list):
                yield "area", [_positions(ring, budget) for ring in polygon]


def _positions(items: Any, budget: list[int]) -> list[Point]:
    points: list[Point] = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, list) and len(item) >= 2:
            point = _point(item[0], item[1], item[2] if len(item) > 2 else None)
            if point is not None:
                points.append(point)
    _spend(budget, len(points))
    return points


def _spend(budget: list[int], count: int) -> None:
    budget[0] -= count
    if budget[0] < 0:
        raise ViewerFileError(tr("File too large"))


# -- XML formats -----------------------------------------------------------


def _local(tag: Any) -> str:
    return tag.rpartition("}")[2] if isinstance(tag, str) else ""


def _events(data: bytes, ctx: Optional[JobContext]) -> Iterable[tuple[str, Any, str]]:
    """Start and end events with local tag names; entities and DTDs are refused."""
    from defusedxml import ElementTree
    from defusedxml.common import DefusedXmlException

    try:
        for number, (event, element) in enumerate(ElementTree.iterparse(io.BytesIO(data), events=("start", "end"))):
            if ctx is not None and number % 5000 == 0:
                ctx.check()
            yield event, element, _local(element.tag)
    except DefusedXmlException as exc:
        raise ValueError(type(exc).__name__) from exc


def _read_gpx(data: bytes, ctx: Optional[JobContext]) -> GeoDocument:
    document = GeoDocument([])
    budget = [MAX_POINTS]
    current: Optional[GeoFeature] = None
    path: list[str] = []
    elevation, time, name = "", "", ""
    for event, element, tag in _events(data, ctx):
        if event == "start":
            path.append(tag)
            if tag in ("trk", "rte"):
                current = GeoFeature("", "line", [] if tag == "trk" else [[]])
                document.features.append(current)
            elif tag == "trkseg" and current is not None:
                current.segments.append([])
            elif tag in ("trkpt", "rtept", "wpt"):
                elevation = time = name = ""
            continue
        path.pop()
        parent = path[-1] if path else ""
        text = (element.text or "").strip()
        if tag == "ele":
            elevation = text
        elif tag == "time" and parent in ("trkpt", "rtept", "wpt"):
            time = text
        elif tag == "name":
            if parent in ("trk", "rte") and current is not None:
                current.name = text
            elif parent == "metadata" or (parent == "gpx" and not document.title):
                document.title = text
            else:
                name = text
        elif tag in ("trkpt", "rtept", "wpt"):
            point = _point(element.get("lon"), element.get("lat"), elevation)
            if point is not None:
                _spend(budget, 1)
                if tag == "wpt":
                    document.features.append(GeoFeature(name, "point", [[point]], [time]))
                elif current is not None and current.segments:
                    current.segments[-1].append(point)
                    current.times.append(time)
            element.clear()
        elif tag == "trkseg":
            element.clear()
    if "gpx" not in _root_tag(data):
        raise ViewerFileError(tr("This file contains no readable map data."))
    return document


def _root_tag(data: bytes) -> str:
    return data[:4096].decode("latin-1").lower()


def _read_kml(data: bytes, ctx: Optional[JobContext]) -> GeoDocument:
    document = GeoDocument([])
    budget = [MAX_POINTS]
    path: list[str] = []
    pending: list[GeoFeature] = []
    name, details = "", ""
    track: list[Point] = []
    times: list[str] = []
    for event, element, tag in _events(data, ctx):
        if event == "start":
            path.append(tag)
            if tag == "Placemark":
                pending, name, details = [], "", ""
            elif tag == "Track":
                track, times = [], []
            continue
        path.pop()
        parent = path[-1] if path else ""
        text = (element.text or "").strip()
        if tag == "name":
            if parent == "Placemark":
                name = text
            elif parent == "Document" and not document.title:
                document.title = text
        elif tag == "description" and parent == "Placemark":
            details = text[:500]
        elif tag == "coordinates":
            points = [p for p in (_point(*part.split(",")[:3]) for part in text.split() if "," in part) if p]
            _spend(budget, len(points))
            if parent == "LinearRing" and "innerBoundaryIs" in path and pending and pending[-1].kind == "area":
                pending[-1].segments.append(points)
            else:
                kind = {"Point": "point", "LinearRing": "area"}.get(parent, "line")
                pending.append(GeoFeature("", kind, [points]))
        elif tag == "when":
            times.append(text)
        elif tag == "coord":
            values = text.split()
            point = _point(*values[:3]) if len(values) >= 2 else None
            if point is not None:
                _spend(budget, 1)
                track.append(point)
        elif tag == "Track":
            pending.append(GeoFeature("", "line", [track], times))
        elif tag == "Placemark":
            for feature in pending:
                feature.name, feature.details = name, details
            document.features += pending
            element.clear()
    return document


# -- drawing ---------------------------------------------------------------


@dataclass(frozen=True)
class MapColors:
    line: str
    area: str
    point: str
    selected: str


def render_svg(document: GeoDocument, colors: MapColors, selected: int = -1, size: int = 1000) -> bytes:
    """Draw every feature into a *size* × *size* box; *selected* is emphasized.

    The equirectangular projection is scaled at the middle latitude, so shapes look right
    for anything smaller than a continent.
    """
    if document.bounds is None:
        return b""
    west, south, east, north = document.bounds
    squeeze = max(0.05, math.cos(math.radians((south + north) / 2))) if document.geographic else 1.0
    width, height = (east - west) * squeeze, north - south
    scale = size * 0.94 / (max(width, height) or 1.0)
    left, top = (size - width * scale) / 2, (size - height * scale) / 2

    def project(point: Point) -> tuple[float, float]:
        return left + (point[0] - west) * squeeze * scale, top + (north - point[1]) * scale

    shapes: list[str] = []
    order = [n for n in range(len(document.features)) if n != selected]
    order += [selected] if 0 <= selected < len(document.features) else []
    for number in order:
        feature = document.features[number]
        emphasized = number == selected
        if feature.kind == "point":
            color, radius = (colors.selected, 11) if emphasized else (colors.point, 7)
            shapes += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{color}"/>'
                       for segment in feature.segments for x, y in _thin(map(project, segment))]
            continue
        path = "".join(_path_data(segment, project, feature.kind == "area") for segment in feature.segments)
        if not path:
            continue
        stroke = colors.selected if emphasized else colors.area if feature.kind == "area" else colors.line
        fill = f'fill="{stroke}" fill-opacity="0.18" fill-rule="evenodd"' if feature.kind == "area" else 'fill="none"'
        shapes.append(f'<path d="{path}" {fill} stroke="{stroke}" stroke-width="{3 if emphasized else 2}" '
                      'stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}">'
            + "".join(shapes) + "</svg>").encode()


def _thin(points: Iterable[tuple[float, float]], distance: float = 0.7) -> Iterable[tuple[float, float]]:
    """Drop points that fall onto the same pixel as the previous one."""
    previous: Optional[tuple[float, float]] = None
    last: Optional[tuple[float, float]] = None
    for point in points:
        last = point
        if previous is None or abs(point[0] - previous[0]) + abs(point[1] - previous[1]) >= distance:
            previous = point
            yield point
    if last is not None and last != previous:
        yield last


def _path_data(segment: list[Point], project: Any, closed: bool) -> str:
    points = [f"{x:.1f} {y:.1f}" for x, y in _thin(map(project, segment))]
    if not points:
        return ""
    return "M" + "L".join(points if len(points) > 1 else points * 2) + ("Z" if closed else "")
