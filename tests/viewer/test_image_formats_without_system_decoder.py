"""AVIF, HEIC, Photoshop and RAW files where the system itself has no decoder for them (Linux)."""
from __future__ import annotations

import struct
import sys
import types
from importlib.machinery import ModuleSpec
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from atbcmder.core.file_type_registry import PanelId, resolve_viewer_panel, sniff_bytes
from atbcmder.ui.universal_viewer import image_decoder
from atbcmder.ui.universal_viewer.image_decoder import can_develop_raw, decode_image_page
from atbcmder.ui.universal_viewer.image_panel import ImagePanel
from atbcmder.ui.universal_viewer.layers_dialog import LayersDialog
from atbcmder.ui.universal_viewer.psd_layers import read_psd_layers
from tests.viewer._loading import wait_loaded


@pytest.fixture(autouse=True)
def no_system_decoder(monkeypatch):
    monkeypatch.setattr(image_decoder._CG_LIBS, "ensure_loaded", lambda: False)
    image_decoder._can_open_heif.cache_clear()
    yield
    image_decoder._can_open_heif.cache_clear()


@pytest.fixture
def photoshop(tmp_path) -> Path:
    """A group with one half-transparent layer, below a hidden layer."""
    psd_tools = pytest.importorskip("psd_tools")
    document = psd_tools.PSDImage.new("RGB", (120, 80))
    group = document.create_group(name="Grüppe")
    group.append(document.create_pixel_layer(
        Image.new("RGB", (40, 30), "red"), name="Röd", top=5, left=6, opacity=128))
    document.create_pixel_layer(Image.new("RGB", (20, 10), "blue"), name="Top").visible = False
    path = tmp_path / "picture.psd"
    document.save(str(path))
    return path


def _large_document(path: Path) -> Path:
    """The same file as a large document (``.psb``)."""
    from psd_tools import PSDImage
    document = PSDImage.open(str(path))
    record = document.low_level if hasattr(document, "low_level") else document._record
    record.header.version = 2
    target = path.with_suffix(".psb")
    document.save(str(target))
    return target


def _decoded_size(path: Path) -> tuple[str, int, int]:
    result = decode_image_page(str(path))
    assert result.image is not None, result.error
    return result.decoder, result.image.width(), result.image.height()


def test_avif(qapp, tmp_path):
    path = tmp_path / "a.avif"
    Image.new("RGB", (64, 48), "green").save(path)
    assert resolve_viewer_panel(str(path)).panel is PanelId.IMAGE
    assert sniff_bytes(path.read_bytes()[:64]).kind.value == "image"
    assert _decoded_size(path) == ("pillow", 64, 48)


def test_heic_with_the_optional_package(qapp, tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    path = tmp_path / "a.heic"
    pillow_heif.from_pillow(Image.new("RGB", (64, 48), "green")).save(str(path))
    assert _decoded_size(path) == ("pillow", 64, 48)


def test_heic_without_it_names_the_package(qapp, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "pillow_heif", None)
    path = tmp_path / "a.heic"
    path.write_bytes(b"\0\0\0\x18ftypheic" + b"\0" * 100)
    result = decode_image_page(str(path))
    assert result.image is None and result.missing_package == "pillow-heif"
    panel = ImagePanel()
    panel.load(str(path))
    wait_loaded(panel)
    assert "pillow-heif" in panel.info_lbl.text()
    panel.retranslate_ui()
    assert "pillow-heif" in panel.info_lbl.text()
    panel.cleanup()


def test_photoshop_pictures(qapp, photoshop):
    assert _decoded_size(photoshop)[1:] == (120, 80)
    large = _large_document(photoshop)
    assert resolve_viewer_panel(str(large)).panel is PanelId.IMAGE
    assert _decoded_size(large) == ("psd-tools", 120, 80)
    assert [layer.name for layer in read_psd_layers(str(large))] == ["Top", "Grüppe"]


def test_photoshop_layers(qapp, photoshop):
    top, group = read_psd_layers(str(photoshop))
    assert (top.name, top.visible, top.width, top.height) == ("Top", False, 20, 10)
    child, = group.children
    assert group.is_group and (child.name, child.opacity, child.blending) == ("Röd", 50, "Normal")

    panel = ImagePanel()
    panel.load(str(photoshop))
    wait_loaded(panel)
    assert not panel.btn_layers.isHidden()
    dialog = LayersDialog(panel._layers, panel)
    assert dialog.tree.topLevelItemCount() == 2 and dialog.tree.topLevelItem(1).child(0).text(0) == "Röd"
    dialog.deleteLater()
    panel.cleanup()


def test_damaged_photoshop_files(tmp_path, photoshop):
    data = photoshop.read_bytes()
    path = tmp_path / "broken.psd"
    for position in range(0, min(len(data), 900), 3):
        broken = bytearray(data)
        broken[position] ^= 0xFF
        for raw in (data[:position], bytes(broken)):
            path.write_bytes(raw)
            try:
                read_psd_layers(str(path))
            except ValueError:
                continue


def test_raw_data_with_the_optional_package(qapp, tmp_path, monkeypatch):
    flips = []

    class Raw:
        sizes = types.SimpleNamespace(width=30, height=20)

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def postprocess(self, **options):
            flips.append(options.get("user_flip"))
            return np.full((20, 30, 3), 200, np.uint8)

    module = types.ModuleType("rawpy")
    module.imread = lambda _path: Raw()
    module.__spec__ = ModuleSpec("rawpy", None)
    monkeypatch.setitem(sys.modules, "rawpy", module)
    path = tmp_path / "a.nef"
    path.write_bytes(struct.pack("<2sHIH", b"II", 42, 8, 0) + b"\0" * 64)
    assert can_develop_raw()
    result = decode_image_page(str(path), develop_raw=True)
    assert result.decoder == "rawpy" and result.image.width() == 30
    assert result.image.pixelColor(3, 3).red() == 200
    decode_image_page(str(path), develop_raw=True, exif_rotate=False)
    assert flips == [None, 0]
