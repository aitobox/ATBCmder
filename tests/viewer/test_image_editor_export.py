"""Tests for ImageExportDialog, privacy EXIF stripping, alpha fill, and ExifInspectorDialog."""
from __future__ import annotations

from pathlib import Path
import struct

from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QColor, QImage

from atbcmder.core.image_metadata import (
    extract_categorized_metadata,
    extract_image_metadata,
    has_exif_metadata,
)
from atbcmder.ui.image_editor_export import (
    ExifInspectorDialog,
    ImageExportDialog,
    encode_image_bytes,
)

_SECRET_THUMB = b"SECRET-ORIGINAL-THUMBNAIL-BYTES"


def _make_jpeg_with_exif_gps_and_thumb(path: Path, width: int = 80, height: int = 60) -> Path:
    """Create a real JPEG containing Camera Make/Model, Exif sub-IFD, GPS, and an IFD1 thumbnail."""
    img = QImage(width, height, QImage.Format.Format_RGB32)
    img.fill(QColor(60, 120, 180))
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "JPG", 92)
    buf.close()
    raw_jpg = bytes(ba)

    # Build a valid little-endian EXIF APP1 block with Make, Exif IFD (PixelX/Y, ISO),
    # GPS IFD (37°46'30" N, 122°25'10" W), and an IFD1 thumbnail containing _SECRET_THUMB.
    make_bytes = b"CanonTest\x00"
    lat_rationals = struct.pack("<IIIIII", 37, 1, 46, 1, 30, 1)
    lon_rationals = struct.pack("<IIIIII", 122, 1, 25, 1, 10, 1)

    ifd0_off = 8
    ifd0_entries = 4  # Make, Orientation, ExifIFD, GPSIFD
    ifd0_len = 2 + ifd0_entries * 12 + 4

    exif_off = ifd0_off + ifd0_len
    exif_entries = 3  # PixelX, PixelY, ISO
    exif_len = 2 + exif_entries * 12 + 4

    gps_off = exif_off + exif_len
    gps_entries = 4  # LatRef, Lat, LonRef, Lon
    gps_len = 2 + gps_entries * 12 + 4

    ifd1_off = gps_off + gps_len
    ifd1_entries = 2  # JPEGInterchangeFormat, JPEGInterchangeFormatLength
    ifd1_len = 2 + ifd1_entries * 12 + 4

    data_off = ifd1_off + ifd1_len
    make_off = data_off
    lat_off = make_off + len(make_bytes)
    lon_off = lat_off + len(lat_rationals)
    thumb_off = lon_off + len(lon_rationals)

    def _pack_ifd(entries: list[tuple[int, int, int, int]], nxt: int) -> bytes:
        out = struct.pack("<H", len(entries))
        for tag, typ, count, val in entries:
            out += struct.pack("<HHII", tag, typ, count, val)
        return out + struct.pack("<I", nxt)

    tiff = b"II*\x00" + struct.pack("<I", ifd0_off)
    tiff += _pack_ifd(
        [
            (0x010F, 2, len(make_bytes), make_off),  # Make
            (0x0112, 3, 1, 6),                       # Orientation
            (0x8769, 4, 1, exif_off),                # ExifIFD
            (0x8825, 4, 1, gps_off),                 # GPSIFD
        ],
        ifd1_off,
    )
    tiff += _pack_ifd(
        [
            (0xA002, 4, 1, width),
            (0xA003, 4, 1, height),
            (0x8827, 3, 1, 400),  # ISOSpeedRatings
        ],
        0,
    )
    tiff += _pack_ifd(
        [
            (0x0001, 2, 2, ord("N")),       # GPSLatitudeRef = "N\0"
            (0x0002, 5, 3, lat_off),        # GPSLatitude
            (0x0003, 2, 2, ord("W")),       # GPSLongitudeRef = "W\0"
            (0x0004, 5, 3, lon_off),        # GPSLongitude
        ],
        0,
    )
    tiff += _pack_ifd(
        [
            (0x0201, 4, 1, thumb_off),
            (0x0202, 4, 1, len(_SECRET_THUMB)),
        ],
        0,
    )
    tiff += make_bytes + lat_rationals + lon_rationals + _SECRET_THUMB

    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    path.write_bytes(raw_jpg[:2] + app1 + raw_jpg[2:])
    return path


def test_export_formats_quality_and_live_size_estimate(qtbot, tmp_path: Path) -> None:
    # Textured image so JPEG/WebP quality materially affects encoded size
    img = QImage(160, 120, QImage.Format.Format_ARGB32)
    for y in range(120):
        for x in range(160):
            img.setPixelColor(x, y, QColor((x * 7) % 256, (y * 11) % 256, ((x ^ y) * 5) % 256, 255))

    dlg = ImageExportDialog(img, source_filepath=str(tmp_path / "photo.png"))
    qtbot.addWidget(dlg)

    # PNG is lossless -> quality slider disabled
    assert dlg.selected_format() == "PNG"
    assert not dlg.slider_quality.isEnabled()
    assert dlg.estimated_bytes > 0

    # Export all 4 formats and verify valid readable files
    for fmt, ext in (("PNG", ".png"), ("JPEG", ".jpg"), ("WEBP", ".webp"), ("TIFF", ".tiff")):
        idx = dlg.combo_format.findData(fmt)
        assert idx >= 0
        dlg.combo_format.setCurrentIndex(idx)
        size_est = dlg.update_size_estimate()
        assert size_est > 0
        out_path = tmp_path / f"exported_{fmt.lower()}{ext}"
        assert dlg.export_to_path(str(out_path)) is True
        assert out_path.exists()
        assert out_path.stat().st_size == size_est
        reloaded = QImage(str(out_path))
        assert not reloaded.isNull()
        assert (reloaded.width(), reloaded.height()) == (160, 120)

    # Quality slider affects JPEG estimated file size
    dlg.combo_format.setCurrentIndex(dlg.combo_format.findData("JPEG"))
    assert dlg.slider_quality.isEnabled()
    dlg.slider_quality.setValue(95)
    high_q = dlg.update_size_estimate()
    dlg.slider_quality.setValue(20)
    low_q = dlg.update_size_estimate()
    assert high_q > low_q


def test_export_strip_vs_preserve_exif_and_rgba_background_fill(qtbot, tmp_path: Path) -> None:
    src_jpg = _make_jpeg_with_exif_gps_and_thumb(tmp_path / "secret.jpg")
    assert _SECRET_THUMB in src_jpg.read_bytes()

    img = QImage(str(src_jpg))
    assert not img.isNull()

    # 1. Strip metadata checked (default): zero EXIF, zero GPS, zero thumbnail
    stripped = encode_image_bytes(
        img,
        "JPEG",
        quality=90,
        strip_metadata=True,
        source_filepath=str(src_jpg),
    )
    assert b"Exif\x00\x00" not in stripped
    assert b"CanonTest" not in stripped
    assert _SECRET_THUMB not in stripped

    # 2. Strip metadata unchecked: keeps camera EXIF, ALWAYS scrubs IFD1 thumbnail
    preserved = encode_image_bytes(
        img,
        "JPEG",
        quality=90,
        strip_metadata=False,
        source_filepath=str(src_jpg),
    )
    assert b"Exif\x00\x00" in preserved
    assert b"CanonTest" in preserved
    assert _SECRET_THUMB not in preserved

    # 3. RGBA-to-JPEG custom background fill color
    rgba = QImage(32, 32, QImage.Format.Format_ARGB32)
    rgba.fill(Qt.GlobalColor.transparent)
    dlg = ImageExportDialog(rgba, source_filepath=str(tmp_path / "alpha.png"))
    qtbot.addWidget(dlg)
    dlg.combo_format.setCurrentIndex(dlg.combo_format.findData("JPEG"))
    dlg.set_background_color(QColor("#ff0000"))

    out_red = tmp_path / "flat_red.jpg"
    assert dlg.export_to_path(str(out_red)) is True
    loaded_red = QImage(str(out_red))
    px = loaded_red.pixelColor(16, 16)
    assert px.red() > 230 and px.green() < 25 and px.blue() < 25

    # Black preset
    dlg.set_background_color(QColor("#000000"))
    out_black = tmp_path / "flat_black.jpg"
    assert dlg.export_to_path(str(out_black)) is True
    loaded_black = QImage(str(out_black))
    px_b = loaded_black.pixelColor(16, 16)
    assert px_b.red() < 20 and px_b.green() < 20 and px_b.blue() < 20


def test_shared_metadata_extractor_and_exif_inspector_dialog(qtbot, tmp_path: Path) -> None:
    jpg_path = _make_jpeg_with_exif_gps_and_thumb(tmp_path / "camera.jpg")
    meta = extract_image_metadata(str(jpg_path))
    assert has_exif_metadata(meta)
    assert meta.get("Make") == "CanonTest"
    assert meta.get("ISOSpeedRatings") == "400"
    assert "GPS Coordinates" in meta
    assert "37.775" in meta["GPS Coordinates"]
    assert "122.419" in meta["GPS Coordinates"]

    sections = dict(extract_categorized_metadata(str(jpg_path)))
    assert "File & Dimensions" in sections
    assert "Camera & Lens" in sections
    assert "Exposure" in sections
    assert "GPS Location" in sections

    dlg = ExifInspectorDialog(str(jpg_path))
    qtbot.addWidget(dlg)
    assert dlg.table.rowCount() >= 6

    # Plain PNG without EXIF shows clean empty-EXIF notice
    png_path = tmp_path / "plain.png"
    Image.new("RGB", (24, 16), (10, 20, 30)).save(str(png_path))
    plain_meta = extract_image_metadata(str(png_path))
    assert not has_exif_metadata(plain_meta)
    dlg_plain = ExifInspectorDialog(str(png_path))
    qtbot.addWidget(dlg_plain)
    assert dlg_plain.table.rowCount() > 0
