"""Formats that need an optional package: disc images, data files and 3D models."""
from __future__ import annotations

import io
import os
import sys

import numpy as np
import pytest

from atbcmder.core import file_type_registry as registry
from atbcmder.core.file_type_registry import OPTIONAL_FORMATS, PanelId, resolve_viewer_panel
from atbcmder.ui.quick_view_panel import QuickViewContainer
from atbcmder.ui.universal_viewer.archive_listing import list_archive
from atbcmder.ui.universal_viewer.archive_panel import ArchiveInspectorPanel
from atbcmder.ui.universal_viewer.archive_tree_helper import extract_archive_members, extract_member_for_preview
from atbcmder.ui.universal_viewer.dataset_panel import DatasetPanel
from atbcmder.ui.universal_viewer.dataset_source import PAGE_ROWS, DatasetError, DatasetSource, open_dataset
from atbcmder.ui.universal_viewer.mesh_panel import MeshPanel
from atbcmder.ui.universal_viewer.mesh_reader import read_mesh
from atbcmder.ui.universal_viewer.panel_factory import panel_class_for_file
from atbcmder.ui.universal_viewer.structured_panel import ViewerFileError
from tests.viewer._loading import wait_loaded


def _check() -> None:
    """Nothing is cancelled."""


@pytest.fixture
def installed(monkeypatch):
    """Sets whether optional packages count as installed."""
    return lambda value: monkeypatch.setattr(registry, "is_installed", lambda _module: value)


# -- routing ---------------------------------------------------------------


@pytest.mark.parametrize("extension", OPTIONAL_FORMATS)
def test_f3_shows_the_panel_and_enter_needs_the_package(tmp_path, installed, extension):
    path = tmp_path / f"file{extension}"
    path.write_bytes(b"\x01\x02\x00\x04" * 20)
    compiled = extension == ".obj"
    for available in (True, False):
        installed(available)
        resolution = resolve_viewer_panel(str(path))
        assert resolution.panel is (PanelId.TEXT if compiled else OPTIONAL_FORMATS[extension][0])
        assert resolution.viewable is (available and extension != ".iso" and not compiled)  # discs are mounted


def test_models_stored_as_text(tmp_path, installed):
    installed(False)
    path = tmp_path / "a.obj"
    path.write_text("v 0 0 0\n")
    assert resolve_viewer_panel(str(path)).viewable


@pytest.mark.parametrize("extension", OPTIONAL_FORMATS)
def test_missing_packages_are_named(qapp, tmp_path, monkeypatch, extension):
    package = OPTIONAL_FORMATS[extension][1]
    for name in [name for name in sys.modules if name.partition(".")[0] == package]:
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, package, None)
    path = tmp_path / f"file{extension}"
    path.write_bytes(b"v 0 0 0\n" if extension == ".obj" else b"\x01\x02\x00\x04" * 20)
    panel = panel_class_for_file(str(path))()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    label = getattr(panel, "banner_label", None) or getattr(panel, "error_label", None)
    assert label.isVisible() and f"'{package}'" in label.text()
    panel.cleanup()


def test_quick_view_uses_the_same_panels(tmp_path):
    path = tmp_path / "disc.iso"
    path.write_bytes(b"\0" * 100)
    assert QuickViewContainer._panel_class_for(str(path)) is ArchiveInspectorPanel


# -- disc images -----------------------------------------------------------


def _disc(path, **options) -> None:
    pycdlib = pytest.importorskip("pycdlib")
    image = pycdlib.PyCdlib()
    image.new(**options)
    rock = {"rr_name": "docs"} if "rock_ridge" in options else {}
    joliet = {"joliet_path": "/docs"} if "joliet" in options else {}
    udf = {"udf_path": "/docs"} if "udf" in options else {}
    image.add_directory("/DOCS", **rock, **joliet, **udf)
    rock = {"rr_name": "Größe.txt"} if rock else {}
    joliet = {"joliet_path": "/docs/Größe.txt"} if joliet else {}
    udf = {"udf_path": "/docs/Größe.txt"} if udf else {}
    image.add_fp(io.BytesIO(b"hello"), 5, "/DOCS/READ.TXT;1", **rock, **joliet, **udf)
    if "rock_ridge" in options:
        image.add_symlink("/LINK.;1", rr_symlink_name="link", rr_path="/etc/passwd")
    image.write(str(path))
    image.close()


@pytest.mark.parametrize("options, name", [
    ({}, "DOCS/READ.TXT"), ({"joliet": 3}, "docs/Größe.txt"), ({"rock_ridge": "1.09"}, "docs/Größe.txt"),
    ({"udf": "2.60"}, "docs/Größe.txt")])
def test_disc_images(tmp_path, options, name):
    path = tmp_path / "disc.iso"
    _disc(path, **options)
    entries = {entry[0]: entry for entry in list_archive(str(path)).entries}
    assert entries[name][1] == 5 and entries[name.partition("/")[0]][5]
    assert entries[name][3].startswith("20")
    _folder, copy = extract_member_for_preview(str(path), name, temp_dir=str(tmp_path / "out"))
    with open(copy, "rb") as stream:
        assert stream.read() == b"hello"
    target = tmp_path / "all"
    target.mkdir()
    extract_archive_members(str(path), str(target))
    assert (target / name).read_bytes() == b"hello" and not os.path.lexists(target / "link")


def test_damaged_disc_images(tmp_path):
    path = tmp_path / "disc.iso"
    _disc(path, joliet=3)
    data = path.read_bytes()
    for position in range(32_768, 60_000, 701):
        broken = bytearray(data)
        broken[position] ^= 0xFF
        for raw in (data[:position], bytes(broken)):
            path.write_bytes(raw)
            try:
                list_archive(str(path), max_entries=1000)
            except (ValueError, OSError):
                continue


# -- data files ------------------------------------------------------------


@pytest.fixture
def table():
    pa = pytest.importorskip("pyarrow")
    rows = 2_500
    return pa.table({
        "id": list(range(rows)), "name": [f"n{number}" if number % 2 else None for number in range(rows)],
        "data": [b"\0" * 100] * rows, "list": [[1, 2]] * rows})


def _write(table, path) -> str:
    if path.suffix == ".parquet":
        from pyarrow import parquet
        parquet.write_table(table, path, row_group_size=900)
    else:
        from pyarrow import feather
        feather.write_feather(table, str(path), chunksize=700)
    return str(path)


@pytest.mark.parametrize("extension", [".parquet", ".feather", ".arrow"])
def test_columnar_files_page_by_page(tmp_path, table, extension):
    source = open_dataset(_write(table, tmp_path / f"a{extension}"), _check)
    found, = source.tables
    assert found.rows in (2_500, None) and [column.name for column in found.columns] == table.column_names
    page = source.read_rows(0, 1_000, _check)
    assert len(page) == PAGE_ROWS and page[0][:2] == ("1000", "") and page[1][1] == "n1001"
    assert page[0][2].endswith("(100 B)") and page[0][3] == "[1, 2]"
    assert [row[0] for row in source.read_rows(0, 2_000, _check)] == [str(n) for n in range(2_000, 2_500)]
    assert source.read_rows(0, 9_000, _check) == []


def test_parquet_statistics(tmp_path, table):
    first, name, *_rest = open_dataset(_write(table, tmp_path / "a.parquet"), _check).tables[0].columns
    assert (first.minimum, first.maximum, first.nulls) == ("0", "2499", 0)
    assert name.nulls == 1_250 and first.compression == "SNAPPY" and first.packed and first.size


@pytest.mark.parametrize("extension", [".parquet", ".feather"])
def test_damaged_columnar_files(tmp_path, table, extension):
    path = tmp_path / f"a{extension}"
    data = open(_write(table.slice(0, 200), path), "rb").read()  # noqa: SIM115
    for position in range(0, len(data), max(1, len(data) // 60)):
        broken = bytearray(data)
        broken[position] ^= 0xFF
        for raw in (data[:position], bytes(broken)):
            path.write_bytes(raw)
            try:
                source = open_dataset(str(path), _check)
                source.read_rows(0, 0, _check)
            except (DatasetError, MemoryError):
                continue


def test_duckdb(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    path, secret = tmp_path / "a.duckdb", tmp_path / "secret.csv"
    secret.write_text("a\n1\n")
    with duckdb.connect(str(path)) as connection:
        connection.execute("CREATE TABLE people AS SELECT range AS id, 'P' || range AS \"na\"\"me\" FROM range(1500)")
        connection.execute("CREATE SCHEMA other")
        connection.execute("CREATE TABLE other.empty (x INTEGER)")
        connection.execute("CREATE VIEW few AS SELECT * FROM people WHERE id < 3")
        connection.execute(f"CREATE VIEW outside AS SELECT * FROM read_csv('{secret}')")
    before = path.read_bytes()
    source = open_dataset(str(path), _check)
    numbers = {table.name: number for number, table in enumerate(source.tables)}
    assert set(numbers) == {"people", "other.empty", "few", "outside"}
    assert source.tables[numbers["people"]].rows == 1_500 and source.tables[numbers["few"]].rows is None
    assert source.read_rows(numbers["people"], 1_000, _check)[0] == ("1000", "P1000")
    assert len(source.read_rows(numbers["few"], 0, _check)) == 3
    with pytest.raises(DatasetError):  # a view must not read other files
        source.read_rows(numbers["outside"], 0, _check)
    assert path.read_bytes() == before and sorted(tmp_path.iterdir()) == [path, secret]


def test_hdf5(tmp_path):
    h5py = pytest.importorskip("h5py")
    path, other = tmp_path / "a.h5", tmp_path / "other.bin"
    other.write_bytes(b"secret")
    with h5py.File(path, "w") as file:
        file.attrs["title"] = "Demo"
        group = file.create_group("run")
        group.create_dataset("cube", data=np.arange(24).reshape(4, 3, 2), compression="gzip")
        group.create_dataset("text", data=["ä", "b"], dtype=h5py.string_dtype())
        group.create_dataset("records", data=np.array([(1, 2.5)], dtype=[("n", "i4"), ("x", "f8")]))
        group.create_dataset("wide", shape=(20, 2000, 2000), dtype="f4", chunks=(1, 2000, 2000), compression="gzip")
        group.create_dataset("huge", shape=(3, 10**9), dtype="u1", chunks=(1, 1000))  # almost nothing is stored
        group.create_dataset("long", shape=(5_000,), dtype="S1000000", chunks=(1,))
        file["scalar"] = 5
        file["link"] = h5py.ExternalLink(str(other), "/x")
        file.create_dataset("outside", shape=(6,), dtype="u1", external=[(str(other), 0, 6)])
    source = open_dataset(str(path), _check)
    numbers = {table.name: number for number, table in enumerate(source.tables)}
    assert set(numbers) == {"run/cube", "run/text", "run/records", "run/wide", "run/huge", "run/long", "scalar", "outside"}
    assert ("@title", "Demo") in source.facts
    cube = source.tables[numbers["run/cube"]]
    assert cube.rows == 4 and [column.name for column in cube.columns] == ["0,0", "0,1", "1,0", "1,1", "2,0", "2,1"]
    assert source.read_rows(numbers["run/cube"], 1, _check)[0] == ("6", "7", "8", "9", "10", "11")
    assert source.read_rows(numbers["run/text"], 0, _check) == [("ä",), ("b",)]
    assert source.read_rows(numbers["run/records"], 0, _check) == [("1", "2.5")]
    assert source.read_rows(numbers["scalar"], 0, _check) == [("5",)]
    assert source.tables[numbers["run/wide"]].page_rows < 10  # each row unpacks a block of 16 MB
    huge = source.tables[numbers["run/huge"]]
    assert huge.column_count == 10**9 and len(huge.columns) == len(source.read_rows(numbers["run/huge"], 0, _check)[0])
    assert source.tables[numbers["run/long"]].page_rows < 100
    assert source.tables[numbers["outside"]].problem
    with pytest.raises(DatasetError):
        source.read_rows(numbers["outside"], 0, _check)


def test_dataset_panel(qapp, tmp_path, table):
    panel = DatasetPanel()
    panel.show()
    panel.load(_write(table, tmp_path / "a.parquet"))
    wait_loaded(panel)
    assert not panel.tables.isVisible() and panel.page_box.maximum() == 3
    assert panel.rows.model.cell_text(0, 0) == "1" and panel.rows.model.rowCount() == PAGE_ROWS
    panel.page_box.setValue(3)
    wait_loaded(panel)
    assert panel.rows.model.cell_text(0, 1) == "2000" and panel.rows.model.rowCount() == 500
    panel.retranslate_ui()
    assert panel.page_box.value() == 3
    assert "2,500" in panel.cards.as_text()
    panel.cleanup()
    assert panel.rows.model.rowCount() == 0


def test_dataset_panel_learns_where_a_view_ends(qapp, tmp_path, monkeypatch):
    from atbcmder.ui.universal_viewer import dataset_panel
    from atbcmder.ui.universal_viewer.dataset_source import DatasetColumn, DatasetTable

    class Source(DatasetSource):
        def read_tables(self, check):
            self.tables = [DatasetTable("empty", [], 0), DatasetTable("view", [DatasetColumn("a", "int")], None)]

        def read_rows(self, number, start, check):
            return [(str(row),) for row in range(start, min(start + PAGE_ROWS, 1_200))]

    source = Source("x")
    source.read_tables(_check)
    monkeypatch.setattr(dataset_panel, "open_dataset", lambda _path, _check: source)
    path = tmp_path / "a.duckdb"
    path.write_bytes(b"x")
    panel = DatasetPanel()
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert panel._table().name == "view" and panel.page_box.maximum() > 1_000
    panel.page_box.setValue(2)
    wait_loaded(panel)
    assert panel.page_box.maximum() == 2 and panel._table().rows == 1_200
    panel.cleanup()


# -- 3D models -------------------------------------------------------------


@pytest.fixture
def trimesh():
    return pytest.importorskip("trimesh")


@pytest.mark.parametrize("kind", ["stl", "obj", "ply", "glb"])
def test_mesh_measurements(tmp_path, trimesh, kind):
    path = tmp_path / f"box.{kind}"
    trimesh.creation.box((1, 2, 3)).export(str(path))
    info = read_mesh(str(path), _check)
    assert (info.vertices, info.faces, info.watertight) == (8, 12, True)
    assert sorted(round(length, 4) for length in info.size) == [1, 2, 3]
    assert info.area == pytest.approx(22) and info.volume == pytest.approx(6)
    assert info.edges.shape == (18, 2, 3) and np.linalg.norm(info.edges, axis=2).max() == pytest.approx(1)


def test_scene_with_side_files(tmp_path, trimesh):
    scene = trimesh.Scene()
    scene.add_geometry(trimesh.creation.box((1, 1, 1)), node_name="Box")
    scene.add_geometry(trimesh.creation.box((1, 1, 1)), node_name="Far",
                       transform=trimesh.transformations.translation_matrix((9, 0, 0)))
    folder = tmp_path / "inner"
    folder.mkdir()
    for name, data in trimesh.exchange.gltf.export_gltf(scene).items():
        (folder / name).write_bytes(data)
    info = read_mesh(str(folder / "model.gltf"), _check)
    assert info.parts == 2 and info.size[0] == pytest.approx(10) and {"Box", "Far"} <= set(info.nodes)
    # Files outside the folder of the model are out of reach.
    buffers = sorted(folder.glob("*.bin"))
    for buffer in buffers:
        buffer.rename(tmp_path / buffer.name)
    text = (folder / "model.gltf").read_text()
    for buffer in buffers:
        text = text.replace(f'"{buffer.name}"', f'"../{buffer.name}"')
    (folder / "model.gltf").write_text(text)
    with pytest.raises(ViewerFileError):
        read_mesh(str(folder / "model.gltf"), _check)


def test_large_meshes_are_drawn_roughly_first(tmp_path, trimesh, monkeypatch):
    from atbcmder.ui.universal_viewer import mesh_reader
    monkeypatch.setattr(mesh_reader, "QUICK_FACES", 100)
    monkeypatch.setattr(mesh_reader, "MAX_EDGES", 1_000)
    path = tmp_path / "ball.stl"
    trimesh.creation.icosphere(subdivisions=4).export(str(path))
    seen = []
    info = read_mesh(str(path), _check, seen.append)
    assert seen[0].watertight is None and seen[0].faces == info.faces == 5_120
    assert info.simplified and 500 < len(info.edges) <= 1_000


def test_damaged_models(tmp_path, trimesh):
    for kind in ("stl", "ply", "glb", "obj"):
        path = tmp_path / f"box.{kind}"
        trimesh.creation.box((1, 2, 3)).export(str(path))
        data = path.read_bytes()
        for position in range(0, len(data), max(1, len(data) // 25)):
            broken = bytearray(data)
            broken[position] ^= 0xFF
            for raw in (data[:position], bytes(broken)):
                path.write_bytes(raw)
                try:
                    read_mesh(str(path), _check)
                except ViewerFileError:
                    continue


def test_mesh_panel(qapp, tmp_path, trimesh):
    path = tmp_path / "box.stl"
    trimesh.creation.box((1, 2, 3)).export(str(path))
    panel = MeshPanel()
    panel.resize(700, 400)
    panel.show()
    panel.load(str(path))
    wait_loaded(panel)
    assert "12" in panel.cards.as_text() and panel.view._edges is not None
    view = panel.view
    panel.view_buttons["front"].click()
    lines = view.projected(view._edges)
    wide, high = np.ptp(lines[:, ::2]), np.ptp(lines[:, 1::2])
    assert high / wide == pytest.approx(3)  # the front of a model 1 wide and 3 high
    panel.view_buttons["top"].click()
    lines = view.projected(view._edges)
    assert np.ptp(lines[:, 1::2]) / np.ptp(lines[:, ::2]) == pytest.approx(2)
    panel.zoom_in()
    view.rotate(1, 0.2)
    assert view.zoom > 1 and not view.grab().isNull()
    panel.reset_zoom()
    assert view.zoom == 1
    panel.cleanup()
    assert view._edges is None
