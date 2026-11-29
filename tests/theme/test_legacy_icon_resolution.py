"""Legacy 24x24 theme icons resolve to Retina-quality artwork (#304)."""
from PySide6.QtCore import QSize

from atbcmder.ui.utils import get_action_icon, legacy_icon
from tests._paths import ATBCMDER_ROOT

ICONS = ATBCMDER_ROOT / "resources" / "icons"


def _legacy_stems() -> list[str]:
    return sorted(p.stem for p in ICONS.glob("*.png")
                  if "@" not in p.stem and not p.stem.startswith("tray_icon"))


def test_every_legacy_png_has_higher_resolution_artwork() -> None:
    missing = [s for s in _legacy_stems()
               if not (ICONS / "scalable" / f"{s}.svg").is_file()
               and not (ICONS / "hires" / f"{s}.png").is_file()]
    assert missing == []


def test_svg_artwork_renders_full_device_pixels(qapp) -> None:
    icon = legacy_icon("cm_markplus")
    assert icon is not None
    image = icon.pixmap(QSize(24, 24), 2).toImage()
    assert image.width() == 48
    assert any(image.pixelColor(x, y).alpha() > 0
               for x in range(48) for y in range(48))


def test_png_fallback_includes_hires_raster(qapp) -> None:
    stem = next(s for s in _legacy_stems()
                if not (ICONS / "scalable" / f"{s}.svg").is_file())
    icon = legacy_icon(stem)
    assert icon is not None
    assert max(s.width() for s in icon.availableSizes()) > 24


def test_unknown_legacy_icon_returns_none() -> None:
    assert legacy_icon("no-such-icon-anywhere") is None


def test_action_icon_uses_legacy_svg(qapp) -> None:
    # cm_MarkPlus has no Lucide mapping, so it reaches the legacy fallback.
    icon = get_action_icon("cm_MarkPlus", size=24)
    assert not icon.isNull()
    assert icon.pixmap(QSize(24, 24), 2).toImage().width() == 48
