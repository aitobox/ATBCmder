"""Ed25519 signatures for Linux update artifacts.

Release builds sign each Linux package with ``scripts/linux/sign_artifacts.py``. The signature
covers a message that binds the artifact's exact file name and its SHA-256 digest, so a valid
older package cannot be renamed on the CDN to pose as a newer version.

``LINUX_UPDATE_PUBLIC_KEY_HEX`` is empty until the release key is generated (see docs/build.md). While
it is empty no signature verifies, and the Linux updater only tells the user about new versions.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

# 32-byte Ed25519 release public key as 64 hex digits. Empty: Linux self-update is disabled.
LINUX_UPDATE_PUBLIC_KEY_HEX = ""

SIGNED_MESSAGE_PREFIX = "atbcmder-update-v1"
SIGNATURE_SIZE = 64
_CHUNK_SIZE = 1 << 20
_HEX_RE = re.compile(r"[0-9a-fA-F]+")


class SignatureVerificationError(Exception):
    """An update artifact's checksum or signature did not verify."""


def signing_configured(public_key_hex: str = LINUX_UPDATE_PUBLIC_KEY_HEX) -> bool:
    """Return whether a usable release public key is set."""
    try:
        _load_public_key(public_key_hex)
    except SignatureVerificationError:
        return False
    return True


def parse_signature_bytes(raw: bytes | str) -> bytes:
    """Decode a detached signature: 64 raw bytes, or 128 hex digits, or base64 text."""
    if isinstance(raw, bytes) and len(raw) == SIGNATURE_SIZE:
        return raw
    try:
        text = raw.decode("ascii") if isinstance(raw, bytes) else raw
    except UnicodeDecodeError as exc:
        raise SignatureVerificationError("signature is neither raw bytes nor text") from exc
    text = "".join(text.split())
    if not text:
        raise SignatureVerificationError("signature is empty")
    if len(text) == SIGNATURE_SIZE * 2 and _HEX_RE.fullmatch(text):
        return bytes.fromhex(text)
    try:
        decoded = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SignatureVerificationError("signature is not hex or base64") from exc
    if len(decoded) != SIGNATURE_SIZE:
        raise SignatureVerificationError(f"signature must be {SIGNATURE_SIZE} bytes, got {len(decoded)}")
    return decoded


def compute_file_sha256(file_path: str | Path) -> str:
    """Return the file's SHA-256 as 64 lowercase hex digits, read in 1 MiB chunks."""
    digest = hashlib.sha256()
    with Path(file_path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_signed_message(filename: str, sha256_hex: str) -> bytes:
    """Return the bytes that are signed for ``filename`` with digest ``sha256_hex``."""
    if "/" in filename or "\n" in filename or not filename:
        raise ValueError(f"not a plain file name: {filename!r}")
    return f"{SIGNED_MESSAGE_PREFIX}\n{filename}\n{sha256_hex.lower()}\n".encode()


def _load_public_key(public_key_hex: str) -> Ed25519PublicKey:
    key_hex = (public_key_hex or "").strip()
    if len(key_hex) != 64 or not _HEX_RE.fullmatch(key_hex):
        raise SignatureVerificationError("no valid Linux update public key is configured")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_hex))


def verify_artifact_signature(
    file_path: str | Path,
    sig_data: bytes | str,
    *,
    expected_filename: str | None = None,
    public_key_hex: str = LINUX_UPDATE_PUBLIC_KEY_HEX,
) -> str:
    """Verify ``file_path`` against its detached signature and return its SHA-256.

    ``expected_filename`` is the name the release was published under; it defaults to the file's
    own name. Raises :class:`SignatureVerificationError` when anything does not match.
    """
    path = Path(file_path)
    public_key = _load_public_key(public_key_hex)
    signature = parse_signature_bytes(sig_data)
    filename = expected_filename or path.name
    try:
        sha256_hex = compute_file_sha256(path)
    except OSError as exc:
        raise SignatureVerificationError(f"cannot read {path.name}: {exc}") from exc
    try:
        public_key.verify(signature, build_signed_message(filename, sha256_hex))
    except (InvalidSignature, ValueError) as exc:
        raise SignatureVerificationError(f"signature does not match {filename}") from exc
    return sha256_hex
