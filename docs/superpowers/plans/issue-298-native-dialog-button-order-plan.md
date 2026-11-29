# Plan — Issue #298 native dialog button order

1. Rewrite `tests/theme/test_dialog_button_order.py` for native roles (fails on old style).
2. Replace `UnifiedDialogButtonStyle` with `NativeDialogStyle`; drop `_ensure_button_order`;
   add `install_native_dialog_style()` and installed-style tracking; update theme_manager/main.
3. Migrate each hand-built row to `QDialogButtonBox` (keep attribute names).
4. Fix DestructiveRole Cancel buttons.
5. Verify: `pytest tests/panels tests/theme tests/vfs/test_connection_manager_dialog.py` and `ruff check src`.
