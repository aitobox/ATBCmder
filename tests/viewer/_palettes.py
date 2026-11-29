"""Light and dark application palettes for tests that need a fixed appearance.

These replace the retired ``create_dark_palette``/``create_light_palette`` helpers and use
the same tokens as the stylish theme.
"""

from PySide6.QtGui import QPalette

from atbcmder.core.theme_styles import build_palette
from atbcmder.core.theme_tokens import AppearanceState, resolve_tokens


def create_dark_palette() -> QPalette:
    return build_palette(resolve_tokens(AppearanceState(dark=True)))


def create_light_palette() -> QPalette:
    return build_palette(resolve_tokens(AppearanceState(dark=False)))
