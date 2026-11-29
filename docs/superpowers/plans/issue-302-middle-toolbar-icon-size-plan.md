# Plan — Issue #302 middle toolbar icon size

1. Measure the painted icon in an offscreen grab vs. the unscaled pixmap.
2. Test: painted icon not smaller than its pixmap, hit target >= 24px, both orientations.
3. Fix padding and button size in `MiddleToolBarWidget.apply_appearance`.
4. Verify: middle-toolbar related tests, `ruff check src`.
