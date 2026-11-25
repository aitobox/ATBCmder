"""
DSX plugin: Image metadata (EXIF/IPTC/XMP) extraction.
"""

from __future__ import annotations

from typing import Iterator


class ImageMetadataPlugin:
    """DSX plugin for image metadata search."""

    EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".heic"}

    def name(self) -> str:
        return "Image Metadata"

    def description(self) -> str:
        return "Extract EXIF/IPTC/XMP metadata from images"

    def can_handle(self, filepath: str) -> bool:
        from pathlib import Path
        return Path(filepath).suffix.lower() in self.EXTENSIONS

    def extract_content(self, filepath: str) -> Iterator[str]:
        try:
            from PIL import Image  # type: ignore[import-untyped]
            from PIL.ExifTags import TAGS
            with Image.open(filepath) as img:
                info = img.getexif()
                for tag_id, value in info.items():
                    tag = TAGS.get(tag_id, str(tag_id))
                    yield f"{tag}: {value}"
        except ImportError:
            return
        except Exception:
            return