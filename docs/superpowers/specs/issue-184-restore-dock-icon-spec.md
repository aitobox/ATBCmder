# Issue #184 — Restore Dock icon to resource/AppIcon.icns (2.6.0 regression)

## Root Cause
- `resource/AppIcon.icns` is a hand-finished macOS icon (padded squircle + drop shadow). `resource/images/IconComposer-iOS-Default-1024x1024@1x.png` is a different, full-bleed iOS artwork.
- Every build script (`build_app_dmg.sh`, `build_app_nuitka.sh`, `build_app_nuitka_for_store.sh`, `ci/build_target.sh`) ran
  `[ "$LOGO_PATH" -nt "$ICON_PATH" ] && ./scripts/build_icons.sh`, which **overwrites** the official icns with one resampled from the PNG.
  On fresh checkouts / CI runners, file mtimes are checkout-order dependent, so the PNG can look "newer" and silently replace the icon that is
  bundled into `Contents/Resources`, passed to `--macos-app-icon`, and shipped in the `resource/` data dir.
- Runtime: `get_app_icon_path()` falls back to PNG artwork (IconComposer / `logo.png`) even inside a `.app` bundle, and `_configure_application_icon`
  feeds that to `NSApplication.setApplicationIconImage_`, overriding the bundle's native `CFBundleIconFile`.

## Design (autonomous, >=90% confidence)
1. Build scripts treat the committed `resource/AppIcon.icns` as the single source of truth: never regenerate it; abort with a clear error if missing.
2. After copying into the bundle, verify `Contents/Resources/AppIcon.icns` is byte-identical to `resource/AppIcon.icns` (`cmp -s`), abort otherwise.
3. `get_app_icon_path()` skips the PNG fallbacks when running inside a `.app` bundle (Info.plist next to `Contents/MacOS`), so the runtime defers to
   the native `CFBundleIconFile` instead of an alternate logo.
4. `build_icons.sh` stays as a manual tool (unchanged behaviour), only no longer auto-invoked.

## Edge cases
- icns missing in checkout → build fails fast with message (instead of shipping wrong art).
- Bundle Resources copy corrupted/pruned → `cmp` gate fails the build.
- Source / standalone runs keep the PNG fallback (dev convenience) when icns is absent.

## Task List
- [x] Task 1: Regression tests (build scripts never auto-regenerate icns; bundle mode skips PNG fallback)
- [x] Task 2: Remove `-nt` auto-regeneration from 4 build scripts, add missing-icns guard
- [x] Task 3: Add post-copy `cmp` integrity gate in all 5 packaging scripts
- [x] Task 4: Bundle-aware `get_app_icon_path()` fallback
- [x] Task 5: Full test suite + grill audit
