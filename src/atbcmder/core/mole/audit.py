"""Compatibility shim for atbcmder.core.mole.audit -> atbcmder.core.atbsys.audit."""

from atbcmder.core.atbsys.audit import (
    get_operations_log_path,
    log_clean_operation,
    log_uninstall_operation,
)

__all__ = [
    "get_operations_log_path",
    "log_clean_operation",
    "log_uninstall_operation",
]
