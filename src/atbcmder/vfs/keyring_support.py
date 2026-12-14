"""Shared keyring helpers for connection passwords and cloud sign-ins."""

from __future__ import annotations

import sys


def is_no_backend_error(exc: BaseException) -> bool:
    """True if *exc* means no keyring backend exists (no Secret Service or KWallet).

    Only Linux sessions fall back to memory for this; on macOS the Keychain is
    always present, so any failure there stays an error that protects saved secrets.
    """
    if sys.platform == "darwin":
        return False
    try:
        from keyring.errors import NoKeyringError
    except Exception:
        return False
    return isinstance(exc, NoKeyringError)
