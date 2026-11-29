# Plan — Issue #303 accessibility baseline

1. Runtime audit script over the ten dialogs (buddies, icon-only names, tab back-jumps).
2. `ui/accessibility.py` helpers; hook into the QDialog patch, main window and viewers.
3. Options: visual tab order per page; scroll areas NoFocus.
4. Viewer/PDF/pagination controls: NoFocus → TabFocus.
5. Tests in `tests/theme/test_accessibility_baseline.py`; full suite.
