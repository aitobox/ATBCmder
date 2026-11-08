# Plan: Issue #187

1. tests/test_drive_utils.py: sandbox test with fake real home (patch
   `drive_utils.expand_user`), verify drives resolve under real home. Then
   switch drive_utils to `expand_user`.
2. Tests: unreadable CloudStorage + fake installed apps -> placeholders with
   `accessible=False`; readable -> no placeholders. Implement.
3. tests: FilePanel drive selection with sandbox + unreadable path opens the
   dialog (patched), on grant refreshes + navigates, on cancel restores combo.
   Implement in file_panel.py.
4. Add zh_CN etc. translations for new strings via the locale tooling.
5. `PYTHONPATH=src conda run -n ATBCmder python -m pytest tests/ -q`.
