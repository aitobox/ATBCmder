# Issue #298 — Native dialog button order

Parent Epic: #297 (Step 1 of 7)

## Problem
`UnifiedDialogButtonStyle` forced `WinLayout` (OK before Cancel, Yes before No) on every
platform and `_ensure_button_order` re-sorted Yes/No buttons by text. That is the reverse of
Apple's HIG. Hand-built button rows disagreed with each other.

## Design
- `NativeDialogStyle` (renamed) no longer overrides `SH_DialogButtonLayout`; it only hides
  underlined mnemonics on macOS. Qt's platform theme decides the order (macOS: Cancel left
  of the default button, alternatives on the far left).
- `_ensure_button_order` is removed.
- A style sheet wraps the application style in Qt's private `QStyleSheetStyle`, so the
  installed proxy is tracked in `_installed_style`; `apply_native_dialog_style()` (called on
  every dialog show) no longer re-wraps the style.
- Hand-built rows move to `QDialogButtonBox` with explicit roles; the default button is set
  explicitly. Attribute names are kept so callers and tests are unaffected:
  copy, network password, multi-rename, network connection, connection manager,
  file-op progress, directory conflict, overwrite, release notes.
- Message boxes that gave Cancel `DestructiveRole` (archive conflict, Full Disk Access
  prompt) now use `RejectRole` and an explicit escape button.
- About dialog keeps its single centred OK button (no order to fix).

## Tasks
- [x] Remove forced WinLayout and text-based Yes/No reordering
- [x] Track the installed style across style sheets
- [x] Migrate hand-built rows to QDialogButtonBox with roles and explicit defaults
- [x] Fix Cancel roles in archive conflict and Full Disk Access prompts
- [x] Tests: role per dialog, macOS visual order, no re-wrap, return codes
- [x] No new UI strings (i18n unchanged)
