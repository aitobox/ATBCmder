"""
Secure export and import helpers for ATBCmder Keychain credentials.

Handles reading/writing VFS passwords and cloud OAuth tokens from/to backup
archives with optional AES-GCM-256 encryption.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

from atbcmder.core.i18n import tr

logger = logging.getLogger(__name__)

KDF_ITERATIONS = 100_000
# Bounds accepted when importing a backup: the iteration count comes from the
# (untrusted) file, so an absurd value must not hang the app in PBKDF2 and a
# tiny one must not silently weaken the key derivation.
MIN_KDF_ITERATIONS = 10_000
MAX_KDF_ITERATIONS = 2_000_000


def _derive_key(password: str, salt: bytes, iterations: int = KDF_ITERATIONS) -> bytes:
    """Derive a 256-bit AES key from a passphrase using PBKDF2-HMAC-SHA256."""
    if not HAS_CRYPTO:
        raise RuntimeError("The 'cryptography' library is required for encrypting credentials.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return kdf.derive(password.encode("utf-8"))


def _validated_iterations(raw: Any) -> int:
    """Return the backup's PBKDF2 iteration count, rejecting out-of-range values."""
    if isinstance(raw, int) and not isinstance(raw, bool):
        if MIN_KDF_ITERATIONS <= raw <= MAX_KDF_ITERATIONS:
            return raw
    raise ValueError(
        tr("The backup file uses an unsupported encryption strength setting and cannot be imported.")
    )


def export_credentials(
    password: Optional[str] = None,
    *,
    allow_plaintext: bool = False,
) -> dict[str, Any]:
    """Export VFS passwords and cloud tokens from system Keychain.

    If *password* is provided, the payload is encrypted using AES-GCM-256 with
    a key derived via PBKDF2-HMAC-SHA256. Without a password the credentials
    are written as plain JSON, which requires the caller to pass
    ``allow_plaintext=True`` after obtaining the user's explicit consent.
    """
    if not password and not allow_plaintext:
        raise ValueError(
            tr("Exporting credentials without a password requires explicit confirmation.")
        )
    from atbcmder.vfs.connection_manager import ConnectionManager
    from atbcmder.vfs.cloud_auth import CloudAuthManager

    cm = ConnectionManager()
    passwords = cm._load_all_passwords()
    tokens = CloudAuthManager._load_all_tokens()

    raw_data = {
        "passwords": passwords,
        "cloud_tokens": tokens,
    }

    if not password:
        return {
            "version": 1,
            "encrypted": False,
            "passwords": passwords,
            "cloud_tokens": tokens,
        }

    if not HAS_CRYPTO:
        raise RuntimeError("The 'cryptography' library is required to encrypt backup credentials.")

    salt = os.urandom(16)
    nonce = os.urandom(12)
    key = _derive_key(password, salt)
    aesgcm = AESGCM(key)

    plaintext = json.dumps(raw_data).encode("utf-8")
    ciphertext = aesgcm.encrypt(nonce, plaintext, None)

    return {
        "version": 1,
        "encrypted": True,
        "kdf": "PBKDF2HMAC-SHA256",
        "salt": salt.hex(),
        "iterations": KDF_ITERATIONS,
        "nonce": nonce.hex(),
        "ciphertext": ciphertext.hex(),
    }


def import_credentials(
    payload: dict[str, Any],
    password: Optional[str] = None,
) -> tuple[int, int]:
    """Import and incrementally merge credentials into the system Keychain.

    Returns a tuple of (passwords_count, tokens_count).
    Raises ValueError on incorrect password or invalid payload.
    """
    passwords, tokens = decode_credentials(payload, password)
    return merge_credentials(passwords, tokens)


def decode_credentials(
    payload: Any,
    password: Optional[str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate and (if needed) decrypt a backup payload without touching the Keychain.

    Returns ``(passwords, cloud_tokens)``.
    Raises ValueError on incorrect password or invalid payload.
    """
    if not isinstance(payload, dict):
        raise ValueError("Malformed credentials payload")
    is_encrypted = payload.get("encrypted", False)

    if is_encrypted:
        if not password:
            raise ValueError("Credentials are encrypted. A password is required.")
        if not HAS_CRYPTO:
            raise RuntimeError("The 'cryptography' library is required to decrypt backup credentials.")

        try:
            salt = bytes.fromhex(payload["salt"])
            nonce = bytes.fromhex(payload["nonce"])
            ciphertext = bytes.fromhex(payload["ciphertext"])
        except (KeyError, TypeError, ValueError) as ex:
            raise ValueError(f"Malformed encrypted credentials payload: {ex}") from ex
        iterations = _validated_iterations(payload.get("iterations", KDF_ITERATIONS))

        key = _derive_key(password, salt, iterations)
        aesgcm = AESGCM(key)

        try:
            decrypted_bytes = aesgcm.decrypt(nonce, ciphertext, None)
            raw_data = json.loads(decrypted_bytes.decode("utf-8"))
        except Exception as ex:
            raise ValueError("Incorrect password for decrypting credentials.") from ex
        if not isinstance(raw_data, dict):
            raise ValueError("Malformed credentials payload")
    else:
        raw_data = payload

    imported_passwords = raw_data.get("passwords", {})
    imported_tokens = raw_data.get("cloud_tokens", {})

    if not isinstance(imported_passwords, dict):
        imported_passwords = {}
    if not isinstance(imported_tokens, dict):
        imported_tokens = {}
    return imported_passwords, imported_tokens


def merge_credentials(
    imported_passwords: dict[str, Any],
    imported_tokens: dict[str, Any],
) -> tuple[int, int]:
    """Incrementally merge decoded credentials into the system Keychain."""
    from atbcmder.vfs.connection_manager import ConnectionManager
    from atbcmder.vfs.cloud_auth import CloudAuthManager

    # Incremental merge into ConnectionManager (VFS_Passwords_JSON)
    cm = ConnectionManager()
    current_pwds = dict(cm._load_all_passwords())
    current_pwds.update(imported_passwords)
    cm._save_all_passwords(current_pwds)

    # Incremental merge into CloudAuthManager (VFS_Cloud_Tokens_JSON)
    current_tokens = dict(CloudAuthManager._load_all_tokens())
    current_tokens.update(imported_tokens)
    CloudAuthManager._save_all_tokens(current_tokens)

    return len(imported_passwords), len(imported_tokens)
