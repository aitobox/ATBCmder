"""Shared image and EXIF/GPS metadata extraction helper.

Used by both Universal Viewer's ``ImagePanel`` and the F4 ``ImageEditorDialog``
so EXIF, sub-IFD, and GPS parsing live in one pure-Python core module with zero
Qt UI dependencies.
"""
from __future__ import annotations

import logging
import os
from typing import Any, BinaryIO

try:
    from PIL import ExifTags, Image
    HAS_PILLOW = True
except ImportError:  # pragma: no cover - Pillow is a runtime dependency
    ExifTags = None  # type: ignore[assignment]
    Image = None  # type: ignore[assignment]
    HAS_PILLOW = False

_log = logging.getLogger(__name__)

_EXIF_IFD_TAG = 0x8769
_GPS_IFD_TAG = 0x8825
_BASIC_KEYS = frozenset({"Format", "Mode", "Size", "File Size"})

_CAMERA_KEYS = (
    "Make",
    "Model",
    "LensMake",
    "LensModel",
    "Software",
    "Orientation",
    "DateTimeOriginal",
    "DateTime",
)
_EXPOSURE_KEYS = (
    "ExposureTime",
    "FNumber",
    "ISOSpeedRatings",
    "PhotographicSensitivity",
    "FocalLength",
    "FocalLengthIn35mmFilm",
    "ExposureBiasValue",
    "Flash",
    "WhiteBalance",
    "MeteringMode",
    "ExposureProgram",
)
_GPS_KEYS = (
    "GPS Coordinates",
    "GPSLatitude",
    "GPSLongitude",
    "GPSAltitude",
)


def format_file_size(num_bytes: int) -> str:
    """Format a byte count into a human-readable string."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _to_float(val: Any) -> float | None:
    """Convert an IFDRational, (num, den) tuple, int, or float to float safely."""
    try:
        if isinstance(val, tuple):
            if len(val) != 2:
                return None
            num_raw: Any = val[0]
            den_raw: Any = val[1]
            den = float(den_raw)
            if den == 0.0:
                return None
            return float(num_raw) / den
        return float(val)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _dms_to_decimal(dms: Any, ref: Any) -> float | None:
    """Convert EXIF GPS (degrees, minutes, seconds) + ref ('N'/'S'/'E'/'W') to decimal degrees."""
    if not isinstance(dms, (tuple, list)) or len(dms) != 3:
        return None
    d = _to_float(dms[0])
    m = _to_float(dms[1])
    s = _to_float(dms[2])
    if d is None or m is None or s is None:
        return None
    dec = d + m / 60.0 + s / 3600.0
    ref_str = str(ref).strip().upper() if ref is not None else ""
    if ref_str in ("S", "W"):
        dec = -abs(dec)
    return dec


def _format_exif_value(name: str, value: Any) -> str | None:
    """Return a clean human-readable representation of an EXIF tag value, or None to skip."""
    if isinstance(value, (bytes, bytearray)):
        return None
    if name == "ExposureTime":
        val = _to_float(value)
        if val is not None and val > 0:
            if val < 1.0:
                denom = int(round(1.0 / val))
                if denom > 0:
                    return f"1/{denom} s"
            return f"{val:g} s"
    elif name == "FNumber":
        val = _to_float(value)
        if val is not None and val > 0:
            return f"f/{val:.1f}"
    elif name in ("FocalLength", "FocalLengthIn35mmFilm"):
        val = _to_float(value)
        if val is not None and val > 0:
            return f"{val:g} mm"
    elif name == "GPSAltitude":
        val = _to_float(value)
        if val is not None:
            return f"{val:.1f} m"

    text = str(value).strip("\x00 ").strip()
    if not text:
        return None
    if len(text) > 200:
        text = text[:197] + "..."
    return text


def _decode_gps_ifd(gps_ifd: Any) -> dict[str, str]:
    """Extract readable GPS metadata from an EXIF GPS sub-IFD mapping."""
    if not gps_ifd or ExifTags is None:
        return {}
    gps_tags: dict[int, str] = getattr(ExifTags, "GPSTAGS", {})
    named: dict[str, Any] = {}
    for tag, val in gps_ifd.items():
        key = gps_tags.get(tag, str(tag))
        named[key] = val

    out: dict[str, str] = {}
    lat = _dms_to_decimal(named.get("GPSLatitude"), named.get("GPSLatitudeRef"))
    lon = _dms_to_decimal(named.get("GPSLongitude"), named.get("GPSLongitudeRef"))
    if lat is not None and lon is not None:
        lat_dir = "N" if lat >= 0 else "S"
        lon_dir = "E" if lon >= 0 else "W"
        out["GPS Coordinates"] = f"{abs(lat):.6f}° {lat_dir}, {abs(lon):.6f}° {lon_dir}"
    elif lat is not None:
        out["GPSLatitude"] = f"{lat:.6f}°"
    elif lon is not None:
        out["GPSLongitude"] = f"{lon:.6f}°"

    if "GPSAltitude" in named:
        alt = _to_float(named["GPSAltitude"])
        if alt is not None:
            ref = named.get("GPSAltitudeRef", 0)
            if ref in (1, b"\x01"):
                alt = -abs(alt)
            out["GPSAltitude"] = f"{alt:.1f} m"
    return out


def extract_image_metadata(
    filepath: str,
    *,
    width: int | None = None,
    height: int | None = None,
    source: BinaryIO | None = None,
) -> dict[str, Any]:
    """Extract basic file/image properties plus IFD0, Exif sub-IFD, and GPS metadata.

    *source* is a picture to read instead of the file, such as one embedded in it.
    Always returns a dictionary (never raises on missing/corrupt files).
    """
    metadata: dict[str, Any] = {}
    if filepath and os.path.exists(filepath):
        try:
            metadata["File Size"] = format_file_size(os.path.getsize(filepath))
        except OSError:
            pass

    if not HAS_PILLOW or Image is None or ExifTags is None or not filepath:
        if width is not None and height is not None:
            metadata["Size"] = f"{width} x {height}"
        return metadata

    try:
        with Image.open(source or filepath) as img:
            if img.format:
                metadata["Format"] = img.format
            if img.mode:
                metadata["Mode"] = img.mode
            metadata["Size"] = f"{img.width} x {img.height}"

            exif = img.getexif()
            if exif:
                for tag, value in exif.items():
                    if tag in (_EXIF_IFD_TAG, _GPS_IFD_TAG):
                        continue
                    decoded = str(ExifTags.TAGS.get(tag, tag))
                    formatted = _format_exif_value(decoded, value)
                    if formatted is not None:
                        metadata[decoded] = formatted

                # Exif sub-IFD (camera exposure, lens, ISO, etc.)
                try:
                    exif_ifd = exif.get_ifd(_EXIF_IFD_TAG)
                except Exception:
                    exif_ifd = None
                if exif_ifd:
                    for tag, value in exif_ifd.items():
                        decoded = str(ExifTags.TAGS.get(tag, tag))
                        formatted = _format_exif_value(decoded, value)
                        if formatted is not None:
                            metadata[decoded] = formatted

                # GPS sub-IFD
                try:
                    gps_ifd = exif.get_ifd(_GPS_IFD_TAG)
                except Exception:
                    gps_ifd = None
                if gps_ifd:
                    metadata.update(_decode_gps_ifd(gps_ifd))
    except Exception as exc:  # EXIF is optional; image viewing/editing still proceeds.
        _log.debug("Failed to extract EXIF metadata from %s: %s", filepath, exc)
        if width is not None and height is not None and "Size" not in metadata:
            metadata["Size"] = f"{width} x {height}"

    return metadata


def has_exif_metadata(metadata: dict[str, Any]) -> bool:
    """Return True if *metadata* contains any EXIF/GPS tags beyond basic file info."""
    return any(k not in _BASIC_KEYS for k in metadata)


def extract_categorized_metadata(
    filepath: str,
    *,
    width: int | None = None,
    height: int | None = None,
) -> list[tuple[str, list[tuple[str, str]]]]:
    """Return metadata grouped into logical sections for the EXIF Inspector dialog.

    Section keys are canonical English strings suitable for ``tr()`` lookup:
    ``"File & Dimensions"``, ``"Camera & Lens"``, ``"Exposure"``, ``"GPS Location"``,
    and ``"Other Metadata"``.
    """
    raw = extract_image_metadata(filepath, width=width, height=height)
    used: set[str] = set()

    def _collect(keys: tuple[str, ...]) -> list[tuple[str, str]]:
        rows: list[tuple[str, str]] = []
        for k in keys:
            if k in raw:
                rows.append((k, str(raw[k])))
                used.add(k)
        return rows

    sections: list[tuple[str, list[tuple[str, str]]]] = []
    file_rows = _collect(("Format", "Mode", "Size", "File Size"))
    if file_rows:
        sections.append(("File & Dimensions", file_rows))

    cam_rows = _collect(_CAMERA_KEYS)
    if cam_rows:
        sections.append(("Camera & Lens", cam_rows))

    exp_rows = _collect(_EXPOSURE_KEYS)
    if exp_rows:
        sections.append(("Exposure", exp_rows))

    gps_rows = _collect(_GPS_KEYS)
    if gps_rows:
        sections.append(("GPS Location", gps_rows))

    other_rows = [(str(k), str(v)) for k, v in raw.items() if k not in used]
    if other_rows:
        sections.append(("Other Metadata", other_rows))

    return sections
