# Plan — Issue #184
1. tests/test_tray_icon.py: add `test_build_scripts_do_not_regenerate_app_icon` (scan scripts for `-nt "$ICON_PATH"` / `build_icons.sh` calls) and
   `test_build_scripts_verify_bundled_icon` (each packaging script contains a `cmp -s` gate); add `test_get_app_icon_path_in_bundle_skips_png_fallback`
   (fake bundle exe, monkeypatch `__file__`-relative root missing icns) → run, expect FAIL.
2. Replace regeneration blocks with `if [ ! -f "$ICON_PATH" ]; then echo error; exit 1; fi` in build_app_dmg.sh, build_app_nuitka.sh,
   build_app_nuitka_for_store.sh, ci/build_target.sh.
3. After each `cp -f ... AppIcon.icns` add `cmp -s` gate (also ci/package_store_pkg.sh).
4. ui/utils.py `get_app_icon_path()`: return None before PNG fallbacks when `Path(sys.executable).parent.parent / "Info.plist"` exists.
5. `PYTHONPATH=src pytest tests/test_main.py tests/test_tray_icon.py -v`, then full suite; `bash -n` on scripts.
