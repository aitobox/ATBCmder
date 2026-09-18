"""Operations Audit Logging for ATBSys integration.

Records all Clean and Uninstall actions to operations.log within
ATBCmder's configured log directory for traceability and user safety.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Sequence

from atbcmder.core.atbsys.schemas import CleanCategory, format_bytes
from atbcmder.core.operation_log import actual_log_path

logger = logging.getLogger(__name__)
_AUDIT_LOCK = threading.RLock()


def get_operations_log_path() -> Path:
    """Return the absolute path to operations.log under ATBCmder's log directory."""
    log_dir = actual_log_path().parent
    return log_dir / "operations.log"


def _write_audit_entry(entry: str) -> None:
    """Safely append an audit line to operations.log."""
    try:
        log_path = get_operations_log_path()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {entry}\n"
        with _AUDIT_LOCK:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
    except Exception as exc:
        logger.error("Failed to write to operations.log: %s", exc)


def log_clean_operation(
    categories: Sequence[CleanCategory],
    freed_bytes: int,
    success: bool,
    dry_run: bool = False,
) -> None:
    """Record a system clean operation in the audit log."""
    status_str = "SUCCESS" if success else "FAILED"
    dry_run_str = " (DRY_RUN)" if dry_run else ""
    freed_str = format_bytes(freed_bytes)

    cat_details = ", ".join(
        f"{c.name}[{c.id}]: {c.items} items, {format_bytes(c.size_bytes)}"
        for c in categories
    )
    entry = (
        f"[CLEAN{dry_run_str}] [STATUS={status_str}] "
        f"Reclaimed: {freed_str} ({freed_bytes} B) | Categories: {cat_details}"
    )
    _write_audit_entry(entry)


def log_uninstall_operation(
    app_name: str,
    bundle_id: str,
    app_path: str,
    remnants_count: int,
    freed_bytes: int,
    remnants_only: bool,
    success: bool,
) -> None:
    """Record an application uninstallation or remnant removal in the audit log."""
    mode_str = "REMNANTS_ONLY" if remnants_only else "FULL"
    status_str = "SUCCESS" if success else "FAILED"
    freed_str = format_bytes(freed_bytes)

    entry = (
        f"[UNINSTALL] [MODE={mode_str}] [STATUS={status_str}] "
        f"App: '{app_name}' (Bundle: {bundle_id or 'none'}, Path: {app_path or 'unknown'}) | "
        f"Remnants: {remnants_count} items | Reclaimed: {freed_str} ({freed_bytes} B)"
    )
    _write_audit_entry(entry)
