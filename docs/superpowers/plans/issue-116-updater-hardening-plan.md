# Plan — Issue #116
1. Write failing tests in tests/codereview/20261106_160000/test_upgrade_hardening.py (TLS ctx verify mode, filename traversal, size cap, sha mismatch, install swap/rollback/detach, non-darwin return, dialog uses InstallWorker).
2. Implement in src/atbcmder/core/upgrade_manager.py (helpers + workers) and src/atbcmder/ui/upgrade_dialog.py.
3. Update legacy tests in tests/test_upgrade_dialog.py for async install.
4. Add translations, compile .mo; sidecar generation in scripts/build_app_dmg.sh.
5. Run focused + full suite.
