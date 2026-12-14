"""Ed25519 signing of Linux update artifacts and its verification in the client."""

from __future__ import annotations

import base64
import os
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from atbcmder.core import update_signing
from atbcmder.core.update_signing import (
    SignatureVerificationError,
    build_signed_message,
    compute_file_sha256,
    parse_signature_bytes,
    verify_artifact_signature,
)
from tests._paths import REPO_ROOT

SIGN_SCRIPT = REPO_ROOT / "scripts" / "linux" / "sign_artifacts.py"
ARTIFACT = "ATBCmder-3.4.0-x86_64.AppImage"


def _keypair():
    private_key = Ed25519PrivateKey.generate()
    seed = private_key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                     serialization.NoEncryption()).hex()
    public = private_key.public_key().public_bytes(serialization.Encoding.Raw,
                                                   serialization.PublicFormat.Raw).hex()
    return private_key, seed, public


@pytest.fixture
def signed(tmp_path):
    private_key, _seed, public = _keypair()
    artifact = tmp_path / ARTIFACT
    artifact.write_bytes(b"\x7fELF fake appimage payload" * 100)
    signature = private_key.sign(build_signed_message(ARTIFACT, compute_file_sha256(artifact)))
    return artifact, signature, public


def test_signed_message_binds_filename_and_digest():
    message = build_signed_message("a.deb", "AB" * 32)
    assert message == f"atbcmder-update-v1\na.deb\n{'ab' * 32}\n".encode()
    with pytest.raises(ValueError):
        build_signed_message("dir/a.deb", "ab" * 32)


def test_valid_signature_verifies_and_returns_digest(signed):
    artifact, signature, public = signed
    digest = verify_artifact_signature(artifact, signature.hex(), public_key_hex=public)
    assert digest == compute_file_sha256(artifact)
    assert len(digest) == 64 and digest == digest.lower()
    assert verify_artifact_signature(artifact, signature, expected_filename=ARTIFACT, public_key_hex=public) == digest


def test_one_changed_byte_fails(signed):
    artifact, signature, public = signed
    data = bytearray(artifact.read_bytes())
    data[10] ^= 0x01
    artifact.write_bytes(bytes(data))
    with pytest.raises(SignatureVerificationError):
        verify_artifact_signature(artifact, signature, public_key_hex=public)


def test_renamed_older_release_cannot_pose_as_newer_version(signed):
    artifact, signature, public = signed
    renamed = artifact.rename(artifact.with_name("ATBCmder-9.9.9-x86_64.AppImage"))
    with pytest.raises(SignatureVerificationError):
        verify_artifact_signature(renamed, signature, public_key_hex=public)
    with pytest.raises(SignatureVerificationError):
        verify_artifact_signature(renamed, signature, expected_filename=renamed.name, public_key_hex=public)
    # Only the name it was signed under verifies.
    assert verify_artifact_signature(renamed, signature, expected_filename=ARTIFACT, public_key_hex=public)


def test_wrong_key_empty_or_malformed_signature_fails(signed):
    artifact, signature, _public = signed
    _other, _seed, other_public = _keypair()
    with pytest.raises(SignatureVerificationError):
        verify_artifact_signature(artifact, signature, public_key_hex=other_public)
    for bad in (b"", "", "zz" * 64, "ab" * 10, b"\xff\xfe" * 10):
        with pytest.raises(SignatureVerificationError):
            verify_artifact_signature(artifact, bad, public_key_hex=_public)


def test_without_a_configured_public_key_nothing_verifies(signed):
    artifact, signature, public = signed
    with pytest.raises(SignatureVerificationError):
        verify_artifact_signature(artifact, signature, public_key_hex="")
    assert not update_signing.signing_configured("")
    assert not update_signing.signing_configured("not hex")
    assert update_signing.signing_configured(public)


def test_parse_signature_accepts_raw_hex_and_base64():
    raw = bytes(range(64))
    assert parse_signature_bytes(raw) == raw
    assert parse_signature_bytes(raw.hex() + "\n") == raw
    assert parse_signature_bytes(raw.hex().encode()) == raw
    assert parse_signature_bytes(base64.b64encode(raw).decode()) == raw


def test_cli_writes_checksums_and_signatures_that_verify(tmp_path):
    _private, seed, public = _keypair()
    names = ("ATBCmder-3.4.0-linux-x86_64.tar.gz", ARTIFACT, "atbcmder_3.4.0_amd64.deb",
             "atbcmder-3.4.0-1.x86_64.rpm")
    for index, name in enumerate(names):
        (tmp_path / name).write_bytes(f"artifact {index}".encode())
    (tmp_path / "PKGBUILD").write_text("pkgver=3.4.0\n", encoding="utf-8")
    env = dict(os.environ, LINUX_UPDATE_SIGNING_KEY=seed)
    subprocess.run([sys.executable, str(SIGN_SCRIPT), "--require-key", str(tmp_path)], check=True, env=env,
                   capture_output=True)
    for name in names:
        artifact = tmp_path / name
        digest = compute_file_sha256(artifact)
        assert (tmp_path / f"{name}.sha256").read_text(encoding="utf-8") == f"{digest}  {name}\n"
        sig = (tmp_path / f"{name}.sig").read_text(encoding="utf-8")
        assert verify_artifact_signature(artifact, sig, public_key_hex=public) == digest
    assert not (tmp_path / "PKGBUILD.sig").exists()


def test_cli_without_key_writes_checksums_only_and_require_key_fails(tmp_path):
    (tmp_path / ARTIFACT).write_bytes(b"payload")
    env = {k: v for k, v in os.environ.items() if k != "LINUX_UPDATE_SIGNING_KEY"}
    subprocess.run([sys.executable, str(SIGN_SCRIPT), str(tmp_path)], check=True, env=env, capture_output=True)
    assert (tmp_path / f"{ARTIFACT}.sha256").is_file()
    assert not (tmp_path / f"{ARTIFACT}.sig").exists()
    result = subprocess.run([sys.executable, str(SIGN_SCRIPT), "--require-key", str(tmp_path)], env=env,
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert "LINUX_UPDATE_SIGNING_KEY" in result.stderr


def test_cli_keygen_prints_a_matching_key_pair():
    result = subprocess.run([sys.executable, str(SIGN_SCRIPT), "--keygen"], check=True, capture_output=True, text=True)
    values = dict(line.split("=", 1) for line in result.stdout.splitlines())
    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(values["LINUX_UPDATE_SIGNING_KEY"]))
    public = private_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    assert values["LINUX_UPDATE_PUBLIC_KEY_HEX"] == public
