"""Tests for atbcmder.smoke_test headless bundle integrity verifier."""
import io
import sys

from atbcmder.smoke_test import CRITICAL_CHECKS, _safe_print, run_smoke_test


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


def test_safe_print_handles_strict_ascii_stream_without_reconfigure(monkeypatch):
    """Verify _safe_print succeeds when stdout rejects non-ASCII and lacks reconfigure."""
    written: list[str] = []

    class _StrictAsciiStream:
        encoding = "ascii"

        def write(self, text: str) -> int:
            text.encode("ascii")
            written.append(text)
            return len(text)

        def flush(self) -> None:
            pass

    monkeypatch.setattr(sys, "stdout", _StrictAsciiStream())
    _safe_print("🚀 ATBCmder Post-Packaging Smoke Test ✅")
    output = "".join(written)
    assert "ATBCmder Post-Packaging Smoke Test" in output


def test_run_smoke_test_succeeds_under_strict_ascii_stdio(monkeypatch):
    """Verify run_smoke_test configures/falls back cleanly under strict ASCII stdout."""
    buffer = io.BytesIO()
    ascii_stdout = io.TextIOWrapper(buffer, encoding="ascii", errors="strict")
    ascii_stderr = io.TextIOWrapper(io.BytesIO(), encoding="ascii", errors="strict")
    monkeypatch.setattr(sys, "stdout", ascii_stdout)
    monkeypatch.setattr(sys, "stderr", ascii_stderr)
    assert run_smoke_test() == 0
    ascii_stdout.flush()
    assert b"Smoke test PASSED" in buffer.getvalue()
