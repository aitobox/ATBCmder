# SDD ledger — plan: docs/superpowers/plans/2026-10-20-default-theme-refinement.md
Spec: docs/superpowers/specs/2026-10-20-default-theme-refinement-design.md (approved)
Execution: Native, user confirmed 2026-10-20. Base 353998f3.
Pre-flight: 1→2→3 AppearanceState/ThemeTokens signatures agree; immutable native colors need a copied mapping.
Pre-flight: 3→5→9 typography and state consumers agree; refresh must preserve model context.
Pre-flight: 7→8 toolbar resolver and persisted definitions agree; raw XML normalization precedes defaults.
Pre-flight: 9→10→12 capacity/retranslation interfaces agree.
Ruling: Child widgets use retranslate_all rather than direct language subscriptions — project i18n skill explicitly forbids child subscriptions — risk if wrong: standalone widgets need explicit retranslation by their owner.
Task 1: complete (commits 353998f..e75d2b4, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_tokens.py -q → 11 passed in 0.15s)
Task 2: complete (commits e75d2b4..1b9010d, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_appearance.py tests/test_theme_manager.py -q → 16 passed in 1.85s)
Task 3: complete (commits 1b9010d..afbead5, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_controls.py tests/test_typography.py tests/test_theme_manager.py -q → 16 passed in 1.87s)
Task 4: complete (commits afbead5..5ae03fc, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_accessibility.py tests/test_rich_tooltip.py tests/test_toolbars_rich_tooltip.py tests/test_segmented_control.py -q → 22 passed in 3.76s)
Task 5: complete (commits 5ae03fc..390a27b, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_file_row_style.py tests/test_stylish_table_view.py tests/test_panel_focus_and_move_selection.py -q → 14 passed in 1.90s)
Task 5: repaired externally lost branch reference using identical tree and original parent; orphan snapshot preserved at refs/backup/default-theme-refinement-orphan.
Task 6: complete (commits 390a27b..43ead48, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_action_icon_variants.py tests/test_toolbar_options_save.py tests/test_ui_utils.py -q → 14 passed in 0.99s)
Task 7: complete (commits 43ead48..f5da68f, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_toolbar_appearance.py tests/test_config.py tests/test_toolbar_options_save.py tests/test_main_window_toolbar.py -q → 38 passed in 2.50s)
Task 8: Ruling: Qt native extension can expand the toolbar in place on macOS instead of opening a popup — preserve the platform behavior and original actions rather than private Qt API overrides — risk if wrong: toolbar may temporarily grow when expanded.
Task 8: complete (commits f5da68f..89ee830, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_toolbar_layout.py tests/test_toolbar_manager.py tests/test_main_window_toolbar.py tests/test_toolbar_options_save.py -q → 26 passed in 4.25s)
Task 9: complete (commits 89ee830..5ab444f, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_panel_header_layout.py tests/test_breadcrumb_bar.py tests/test_middle_toolbar.py tests/test_tab_focus.py -q → 41 passed in 8.26s)
Task 10: complete (commits 5ab444f..f7fb989, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_storage_meter.py tests/test_storage_meter_i18n.py tests/test_panel_header_layout.py -q → 13 passed in 2.65s)
Task 11: complete (commits f7fb989..43abe3c, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_dialog_layout.py tests/test_page_general_layout.py tests/test_dialog_focus.py tests/test_fkeys_rich_tooltip.py tests/test_copy_dialog.py tests/test_search_dlg.py tests/test_properties.py -q → 39 passed in 7.89s)
Task 12: complete (commits 43abe3c..367071c, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_i18n.py tests/test_i18n_all_languages.py tests/test_tooltip_i18n.py tests/test_storage_meter_i18n.py tests/test_dialogs_i18n.py -q → 34 passed in 11.70s)
Task 13: complete (commits 367071c..6bd2588, tests: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/test_theme_integration.py tests/test_theme_package_resources.py -q → 10 passed in 7.11s)
Final review: fresh read-only reviewer gpt-6-astra, range 353998f3..6bd25883. No Critical; seven Important accepted by user effect; three Minor deferred. Full-suite discovery added image-editor status-button clipping to the same fix pass.
Final: Ruling: Existing English selection statistics remain unchanged — this branch does not add that text or behavior and the review report identifies the baseline limitation — cost if wrong: Chinese users still see an English selection summary.
Final: minor (deferred): Include the 22 px mark slot in filename size hints and truncation-tooltip measurement.
Final: minor (deferred): Change legacy license badge selectors from QLabel to QToolButton for other themes.
Final: minor (deferred): Retranslate the collapsed breadcrumb button when switching language in place.
Final fix pass: 16 reproductions failed and one quoted-macro compatibility case passed before code changes; 17/17 cases then passed, related suite 81/81. Final full suite running. Hover tests now assert approved semantic tokens; toolbar test checks Multi-Rename in More and treats auxiliary widgets separately; header test waits for async model/layout completion.
Final: fixed explicit-theme token preservation — test_explicit_theme_tokens_survive_native_notification RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed persistent HUD colors and compact icons — test_persistent_controls_refresh_with_appearance RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed numeric XML custom-size preservation — test_numeric_explicit_toolbar_size_survives_xml RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed left corner release during layout moves — test_moving_drive_selector_releases_left_corner RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed external macro quotes and Windows backslashes — test_external_macro_expansion_preserves_filename_quotes + test_external_windows_arguments_keep_backslashes RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed native observer disposal — test_native_observers_removed_when_provider_destroyed RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed large Chinese footer text bounds — test_large_chinese_footer_labels_fit_actual_button_width RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final: fixed image editor status control bounds — test_status_bar_buttons_no_overflow RED→GREEN, suite 2821/2821 executed passed; 6 skipped.
Final verification: env PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q → 2821 passed, 6 skipped in 455.91s; git diff --check clean.
Final package: wheel rebuilt; all 263 Python files plus 72 monochrome SVGs and 31 MOs match source, resources parse successfully. App-local light/dark/28pt captures refreshed and inspected.
Final review clean after one TDD fix pass; no re-review. Integration awaits human choice; branch/worktree preserved.
