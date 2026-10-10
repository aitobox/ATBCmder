"""Tests for atbcmder.smoke_test headless bundle integrity verifier."""
from atbcmder.smoke_test import run_smoke_test, CRITICAL_CHECKS


def test_smoke_test_list_not_empty():
    """Verify smoke test includes a comprehensive set of checks."""
    assert len(CRITICAL_CHECKS) >= 50
    modules = {check.module for check in CRITICAL_CHECKS}
    assert "atbcmder.ui.copy_dialog" in modules
    assert "atbcmder.ui.search_dlg" in modules
    assert "docx" in modules
    assert "pptx" in modules


def test_smoke_test_run():
    """Verify run_smoke_test returns 0 when all modules are available."""
    assert run_smoke_test() == 0
