# Plan — Issue #300 theme-unaware widgets

1. Add `bind_theme`/`bind_style`/`theme_tokens`, `success`/`warning` tokens, `accent_button_qss`.
2. Tests first in `tests/theme/test_theme_aware_widgets.py`.
3. Fix each file in the spec table; keep the video HUD dark and the EPUB Night mode as is.
4. Verify: `pytest tests/theme tests/viewer tests/panels tests/packaging tests/system_tools`,
   `ruff check src`, offscreen light/dark screenshots.
