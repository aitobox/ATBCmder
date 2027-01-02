"""Arrays, model headers, compiled Python, pickles and map files in the viewer."""
from __future__ import annotations

import io
import json
import pickle
import py_compile
import struct
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from pytestqt.qtbot import QtBot

from atbcmder.core.file_type_registry import EditorKind, resolve_editor_kind
from atbcmder.ui.universal_viewer import bytecode_reader, geo_reader
from atbcmder.ui.universal_viewer.array_panel import PAGE_ROWS, ArrayPanel
from atbcmder.ui.universal_viewer.array_reader import array_stats, list_arrays, open_array
from atbcmder.ui.universal_viewer.bytecode_panel import BytecodePanel
from atbcmder.ui.universal_viewer.bytecode_reader import read_pickle, read_pyc
from atbcmder.ui.universal_viewer.geo_panel import GeoPanel
from atbcmder.ui.universal_viewer.geo_reader import read_geo
from atbcmder.ui.universal_viewer.model_header_panel import ModelHeaderPanel, short_count
from atbcmder.ui.universal_viewer.model_header_reader import read_model_header
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.structured_panel import StructuredPanel, ViewerFileError
from tests.viewer._loading import wait_loaded


def _open(qtbot: QtBot, panel: StructuredPanel, path: Path) -> Any:
    qtbot.addWidget(panel)
    panel.load(str(path))
    return wait_loaded(panel)


class _Explosive:
    """Unpickling this would call ``print``; the tests make that an error."""

    def __reduce__(self) -> tuple[Any, tuple[str]]:
        return (print, ("executed",))


@pytest.fixture(autouse=True)
def forbid_unpickling(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("untrusted data was unpickled")

    for name in ("load", "loads", "Unpickler"):
        monkeypatch.setattr(pickle, name, refuse)
    assert not hasattr(bytecode_reader, "marshal")  # Python's own imports need marshal.loads, so it stays


@pytest.mark.parametrize("name,panel", [
    ("a.npy", ArrayPanel), ("a.npz", ArrayPanel), ("a.safetensors", ModelHeaderPanel), ("a.gguf", ModelHeaderPanel),
    ("a.pyc", BytecodePanel), ("a.pkl", BytecodePanel), ("a.pickle", BytecodePanel),
    ("a.geojson", GeoPanel), ("a.gpx", GeoPanel), ("a.kml", GeoPanel),
])
def test_damaged_files_open_the_panel_with_a_message(qtbot: QtBot, tmp_path: Path, name: str, panel: type) -> None:
    path = tmp_path / name
    for data in (b"", b"\x80\x04garbage\xff" * 50, b"<a>", b"{"):
        path.write_bytes(data)
        assert panel_class_for_file(str(path)) is panel
        assert panel_class_for_file(str(path), context="quickview") is panel
        view = _open(qtbot, panel(), path)
        assert view.banner_label.text()


# --- NumPy ----------------------------------------------------------------


def test_npy_is_mapped(tmp_path: Path) -> None:
    path = tmp_path / "a.npy"
    np.save(path, np.arange(24.0).reshape(2, 3, 4))
    (info,) = list_arrays(str(path))
    assert (info.shape, info.dtype, info.nbytes) == ((2, 3, 4), "float64", 192)
    assert isinstance(open_array(str(path), info), np.memmap)


def test_npz_maps_stored_and_unpacks_compressed_members(tmp_path: Path) -> None:
    values = {"x": np.arange(5), "y": np.asfortranarray(np.ones((2, 3), np.float32))}
    np.savez(tmp_path / "plain.npz", **values)
    np.savez_compressed(tmp_path / "packed.npz", **values)
    for name, mapped in (("plain.npz", True), ("packed.npz", False)):
        infos = list_arrays(str(tmp_path / name))
        assert [info.name for info in infos] == ["x", "y"]
        for info in infos:
            array = open_array(str(tmp_path / name), info)
            assert isinstance(array, np.memmap) is mapped
            np.testing.assert_array_equal(array, values[info.name])


def test_object_arrays_are_refused(qtbot: QtBot, tmp_path: Path) -> None:
    np.save(tmp_path / "o.npy", np.array([_Explosive()], dtype=object))
    np.savez(tmp_path / "o.npz", bad=np.array([{}], dtype=object), good=np.arange(3))
    (info,) = list_arrays(str(tmp_path / "o.npy"))
    assert info.has_objects
    with pytest.raises(ViewerFileError):
        open_array(str(tmp_path / "o.npy"), info)
    panel = _open(qtbot, ArrayPanel(), tmp_path / "o.npz")
    assert not panel.banner.isHidden() and panel.model.rowCount() == 0
    panel.members.select_source_row(1)
    wait_loaded(panel)
    assert panel.banner.isHidden() and panel.model.rowCount() == 3


def test_statistics() -> None:
    stats = array_stats(np.array([1.0, 3.0, np.nan, np.inf]))
    assert stats is not None
    assert (stats.minimum, stats.maximum, stats.mean, stats.nan, stats.infinite) == (1, 3, 2, 1, 1)
    assert array_stats(np.array(["a"])) is None
    large = array_stats(np.arange(3_000_000))
    assert large is not None and large.sampled and large.minimum == 0 and large.maximum == 2_999_999
    dates = array_stats(np.array(["2024-01-02", "NaT"], dtype="M8[D]"))
    assert dates is not None and str(dates.minimum) == "2024-01-02" and dates.nan == 1


def test_array_panel_slices_and_pages(qtbot: QtBot, tmp_path: Path) -> None:
    cube = np.arange(24).reshape(2, 3, 4)
    np.save(tmp_path / "cube.npy", cube)
    panel = _open(qtbot, ArrayPanel(), tmp_path / "cube.npy")
    panel.slice_boxes[0].setValue(1)
    assert panel.model.data(panel.model.index(2, 3)) == str(cube[1, 2, 3])
    assert "11.5" in panel.cards.as_text()

    np.save(tmp_path / "long.npy", np.arange(PAGE_ROWS + 5))
    panel.load(str(tmp_path / "long.npy"))
    wait_loaded(panel)
    panel.row_page.setValue(2)
    assert panel.model.rowCount() == 5
    assert panel.model.data(panel.model.index(4, 0)) == str(PAGE_ROWS + 4)


@pytest.mark.parametrize("array", [
    np.array(5), np.empty((0, 3)), np.array([(1, "a")], dtype=[("n", "i4"), ("s", "U3")]), np.array([1 + 2j]),
])
def test_unusual_arrays(qtbot: QtBot, tmp_path: Path, array: np.ndarray) -> None:
    np.save(tmp_path / "a.npy", array)
    panel = _open(qtbot, ArrayPanel(), tmp_path / "a.npy")
    assert panel.banner.isHidden()
    assert panel.model.rowCount() == (0 if array.size == 0 else 1)
    if array.dtype.names:
        assert panel.model.data(panel.model.index(0, 1)) == "a"


# --- model headers --------------------------------------------------------


def _safetensors(header: dict[str, Any], data: int) -> bytes:
    raw = json.dumps(header).encode()
    return struct.pack("<Q", len(raw)) + raw + b"\x00" * data


def test_safetensors_header(tmp_path: Path) -> None:
    path = tmp_path / "m.safetensors"
    path.write_bytes(_safetensors({
        "__metadata__": {"format": "pt"},
        "a": {"dtype": "F32", "shape": [2, 3], "data_offsets": [0, 24]},
        "b": {"dtype": "BF16", "shape": [4], "data_offsets": [24, 32]},
    }, 32))
    header = read_model_header(str(path))
    assert (header.parameters, header.metadata, header.notes) == (10, {"format": "pt"}, [])
    assert header.by_dtype() == [("F32", 1, 6, 24), ("BF16", 1, 4, 8)]
    path.write_bytes(path.read_bytes()[:-4])
    assert read_model_header(str(path)).notes


@pytest.mark.parametrize("data", [
    struct.pack("<Q", 1 << 60) + b"{}", struct.pack("<Q", 2) + b"[]", b"abc",
    _safetensors({"a": {"dtype": "F32", "shape": [-1], "data_offsets": [0, 4]}}, 4),
    _safetensors({"a": {"dtype": "F32", "shape": [1], "data_offsets": [4, 0]}}, 4),
])
def test_hostile_safetensors_headers(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "m.safetensors"
    path.write_bytes(data)
    with pytest.raises(ViewerFileError):
        read_model_header(str(path))


def _text(value: str) -> bytes:
    return struct.pack("<Q", len(value)) + value.encode()


def _gguf() -> bytes:
    tokens = [f"token{i}" for i in range(50)]
    metadata = [
        _text("general.architecture") + struct.pack("<I", 8) + _text("llama"),
        _text("llama.context_length") + struct.pack("<II", 4, 8192),
        _text("tokens") + struct.pack("<IIQ", 9, 8, len(tokens)) + b"".join(map(_text, tokens)),
        _text("scores") + struct.pack("<IIQ", 9, 6, 20) + struct.pack("<20f", *range(20)),
    ]
    tensor = _text("weight") + struct.pack("<IQQIQ", 2, 64, 3, 2, 0)
    return b"GGUF" + struct.pack("<IQQ", 3, 1, len(metadata)) + b"".join(metadata) + tensor + b"\x00" * 200


def test_gguf_header(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "m.gguf"
    path.write_bytes(_gguf())
    header = read_model_header(str(path))
    (tensor,) = header.tensors
    assert (tensor.shape, tensor.dtype, tensor.nbytes, tensor.elements) == ((3, 64), "Q4_0", 108, 192)
    assert header.metadata["tokens"].endswith("(50)") and header.metadata["scores"].startswith("[0, 1, 2")
    panel = _open(qtbot, ModelHeaderPanel(), path)
    assert "llama" in panel.cards.as_text() and "8192" in panel.cards.as_text()
    panel.tabs.setCurrentWidget(panel.metadata)
    assert panel.filter_edit is panel.metadata.filter_edit
    for cut in range(4, len(_gguf()) - 200, 7):
        path.write_bytes(_gguf()[:cut])
        with pytest.raises(ViewerFileError):
            read_model_header(str(path))


def test_huge_model_opens_from_its_header(tmp_path: Path) -> None:
    path = tmp_path / "big.safetensors"
    size = 20 * 1024 ** 3
    raw = json.dumps({"a": {"dtype": "F16", "shape": [size // 2], "data_offsets": [0, size]}}).encode()
    with open(path, "wb") as stream:
        stream.write(struct.pack("<Q", len(raw)) + raw)
        stream.truncate(8 + len(raw) + size)
    header = read_model_header(str(path))
    assert header.parameters == size // 2 and not header.notes
    assert short_count(header.parameters) == "10.7 B"


# --- compiled Python ------------------------------------------------------

SOURCE = '''
import os
LIMIT = {1, 2}
BIG = 12345678901234567890123
def area(width, *, height=2.5):
    """Doc."""
    total = width * height
    def inner():
        return total
    try:
        return [inner() for _ in range(3) if total in {1, 2}]
    except ValueError:
        return os.path.join("a", b"b".decode())
class Shape:
    size = 1j
'''


def _compile(tmp_path: Path, **options: Any) -> bytes:
    source = tmp_path / "shape.py"
    source.write_text(SOURCE)
    return Path(py_compile.compile(str(source), cfile=str(tmp_path / "shape.pyc"), **options)).read_bytes()


def test_pyc_listing_matches_dis(tmp_path: Path) -> None:
    import dis
    listing = read_pyc(_compile(tmp_path))
    assert not listing.notes
    expected = io.StringIO()
    dis.dis(compile(SOURCE, str(tmp_path / "shape.py"), "exec"), file=expected)

    def normal(text: str) -> list[str]:
        # Only the description of nested code objects differs from real ones.
        return [line.split("(<code")[0] for line in text.splitlines() if not line.startswith("Disassembly of")]
    assert normal(listing.text) == normal(expected.getvalue())


def test_pyc_of_another_version_and_hash_header(tmp_path: Path) -> None:
    data = _compile(tmp_path, invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)
    assert dict(read_pyc(data).facts).keys() >= {"Source hash"}
    old = (3413).to_bytes(2, "little") + data[2:]
    listing = read_pyc(old)
    assert listing.notes and not listing.text and "3.8" in listing.facts[0][1]


def test_damaged_pyc_never_raises(tmp_path: Path) -> None:
    data = _compile(tmp_path)
    for position in range(16, len(data), 3):
        read_pyc(data[:position])
        read_pyc(data[:position] + bytes([data[position] ^ 0x55]) + data[position + 1:])


# --- pickles --------------------------------------------------------------


def _pickled(value: object, protocol: int) -> bytes:
    return pickle.dumps(value, protocol)


@pytest.mark.parametrize("protocol", range(pickle.HIGHEST_PROTOCOL + 1))
def test_pickle_is_listed_but_not_loaded(protocol: int, capsys: pytest.CaptureFixture[str]) -> None:
    data = _pickled([_Explosive(), "text"], protocol)
    listing = read_pickle(io.BytesIO(data), len(data))
    facts = dict(listing.facts)
    module = "__builtin__" if protocol < 3 else "builtins"
    assert facts["Imports"] == f"{module}.print" and facts["Pickle protocol"] == str(protocol)
    assert "REDUCE" in listing.text and not listing.notes
    assert "executed" not in capsys.readouterr().out


def test_long_arguments_and_listings_are_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _pickled([b"x" * 5_000_000, "é" * 100_000, 1 << 50_000], 4)
    listing = read_pickle(io.BytesIO(data), len(data))
    assert "(5,000,000 bytes)" in listing.text and len(listing.text) < 20_000 and not listing.notes
    monkeypatch.setattr(bytecode_reader, "MAX_OUTPUT_CHARS", 1000)
    many = _pickled(list(range(1000)), 4)
    listing = read_pickle(io.BytesIO(many), len(many))
    assert len(listing.text) <= 1000 and listing.notes


def test_bytecode_panel(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "two.pkl"
    path.write_bytes(_pickled({"a": 1}, 4) + _pickled([2], 2))
    panel = _open(qtbot, BytecodePanel(), path)
    assert panel.pane.text().count("STOP") == 2 and "2" in dict(panel.result.facts)["Pickles in this file"]


# --- maps -----------------------------------------------------------------

GPX = b"""<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><metadata><name>Trip</name></metadata>
<wpt lat="1" lon="2"><name>Camp</name></wpt>
<trk><name>Day 1</name><trkseg>
<trkpt lat="0" lon="0"><ele>10</ele><time>2024-01-01T00:00:00Z</time></trkpt>
<trkpt lat="0" lon="1"><ele>30</ele><time>2024-01-01T01:00:00Z</time></trkpt>
<trkpt lat="0" lon="x"/></trkseg><trkseg><trkpt lat="1" lon="1"><ele>20</ele></trkpt></trkseg></trk></gpx>"""

KML = b"""<kml xmlns="http://www.opengis.net/kml/2.2" xmlns:gx="http://www.google.com/kml/ext/2.2"><Document>
<name>Places</name><Placemark><name>Park</name><Polygon><outerBoundaryIs><LinearRing>
<coordinates>0,0 0,1 1,1 0,0</coordinates></LinearRing></outerBoundaryIs><innerBoundaryIs><LinearRing>
<coordinates>0.1,0.1 0.1,0.2 0.2,0.2 0.1,0.1</coordinates></LinearRing></innerBoundaryIs></Polygon></Placemark>
<Placemark><name>Walk</name><gx:Track><when>2024-01-01T00:00:00Z</when><gx:coord>1 2 3</gx:coord></gx:Track></Placemark>
<Placemark><Point><coordinates>5,6,7</coordinates></Point></Placemark></Document></kml>"""


def test_gpx() -> None:
    document = read_geo(GPX, ".gpx")
    assert (document.title, document.points, document.segments) == ("Trip", 4, 2)
    assert [(f.name, f.kind) for f in document.features] == [("Camp", "point"), ("Day 1", "line")]
    assert document.distance == pytest.approx(111_195, abs=1)
    assert document.elevation == (10, 30, 20)
    assert document.bounds == (0, 0, 2, 1)
    assert (document.started, document.finished) == ("2024-01-01T00:00:00Z", "2024-01-01T01:00:00Z")


def test_kml() -> None:
    document = read_geo(KML, ".kml")
    assert [(f.name, f.kind, len(f.segments)) for f in document.features] == [
        ("Park", "area", 2), ("Walk", "line", 1), ("", "point", 1)]
    assert document.title == "Places"


def test_geojson_geometry_types() -> None:
    def feature(kind: str, coordinates: object) -> dict[str, object]:
        return {"type": "Feature", "properties": {"name": kind}, "geometry": {"type": kind, "coordinates": coordinates}}
    collection = {"type": "FeatureCollection", "features": [
        feature("Point", [1, 2]), feature("MultiLineString", [[[0, 0], [1, 1]], [[2, 2], [3, 3]]]),
        feature("MultiPolygon", [[[[0, 0], [1, 0], [1, 1], [0, 0]]]]), {"type": "Feature", "geometry": None}, 7,
        feature("LineString", [[1], "x", [1, None]]),
    ]}
    document = read_geo(json.dumps(collection).encode(), ".geojson")
    assert [(f.kind, f.point_count) for f in document.features] == [("point", 1), ("line", 4), ("area", 4), ("line", 0)]
    projected = read_geo(b'{"type":"LineString","coordinates":[[500000,4000000],[500100,4000000]]}', ".geojson")
    assert not projected.geographic and projected.distance == 0


@pytest.mark.parametrize("data,extension", [
    (b'<!DOCTYPE x [<!ENTITY a "b">]><gpx>&a;</gpx>', ".gpx"), (b"<html/>", ".gpx"), (b"<kml>", ".kml"),
    (b'{"a": 1}', ".geojson"), (b"[1]", ".geojson"),
])
def test_unusable_maps(data: bytes, extension: str) -> None:
    with pytest.raises(ViewerFileError):
        read_geo(data, extension)


def test_geo_panel(qtbot: QtBot, tmp_path: Path) -> None:
    path = tmp_path / "trip.gpx"
    path.write_bytes(GPX)
    panel = _open(qtbot, GeoPanel(), path)
    assert panel.map.renderer().isValid()
    panel.features.select_source_row(1)
    wait_loaded(panel)
    assert panel.coordinates.model.rowCount() == 3
    assert "111.20 km" in panel.cards.as_text()
    panel.resize(800, 600)
    assert not panel.grab().isNull()
    assert resolve_editor_kind(str(path)) is EditorKind.TEXT


def test_svg_thins_points_on_the_same_pixel() -> None:
    line = [(n / 100_000, 0.0, None) for n in range(100_000)]
    document = geo_reader.GeoDocument([geo_reader.GeoFeature("x", "line", [line])], bounds=(0, 0, 1, 0))
    colors = geo_reader.MapColors("#000", "#000", "#000", "#000")
    assert len(geo_reader.render_svg(document, colors)) < 30_000


def test_npz_with_a_foreign_member(tmp_path: Path) -> None:
    path = tmp_path / "a.npz"
    np.savez(path, x=np.arange(2))
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("readme.txt", "hello")
    infos = list_arrays(str(path))
    assert [bool(info.problem) for info in infos] == [False, True]
