#!/usr/bin/env python3
"""Write checksums and Ed25519 signatures for Linux release artifacts.

    python3 scripts/linux/sign_artifacts.py build/linux/out
        Writes <name>.sha256 for every .AppImage, .deb, .rpm and .tar.gz in the directory, and
        <name>.sig when LINUX_UPDATE_SIGNING_KEY (a 64-hex-digit Ed25519 seed) is set.
        --require-key fails instead of skipping signatures when the key is missing.

    python3 scripts/linux/sign_artifacts.py --keygen
        Prints a new private key (for the LINUX_UPDATE_SIGNING_KEY secret) and its public key
        (for LINUX_UPDATE_PUBLIC_KEY_HEX in src/atbcmder/core/update_signing.py).
"""
from __future__ import annotations

import argparse
import importlib.util
import os
from pathlib import Path
import sys
from types import ModuleType

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def _load_update_signing() -> ModuleType:
    """Load update_signing.py by path so the atbcmder package (and PySide6) is never imported.

    The release containers that run this script have no Qt runtime libraries (libEGL etc.),
    and atbcmder/__init__.py pulls in PySide6.QtWidgets.
    """
    module_path = Path(__file__).resolve().parents[2] / "src" / "atbcmder" / "core" / "update_signing.py"
    spec = importlib.util.spec_from_file_location("_atb_update_signing", module_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


_update_signing = _load_update_signing()
build_signed_message = _update_signing.build_signed_message
compute_file_sha256 = _update_signing.compute_file_sha256

ARTIFACT_SUFFIXES = (".AppImage", ".deb", ".rpm", ".tar.gz")
KEY_ENV = "LINUX_UPDATE_SIGNING_KEY"


def _raw_public_hex(private_key: Ed25519PrivateKey) -> str:
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


def load_private_key(seed_hex: str) -> Ed25519PrivateKey:
    seed_hex = seed_hex.strip()
    if len(seed_hex) != 64:
        raise ValueError(f"{KEY_ENV} must be 64 hex digits")
    return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed_hex))


def artifacts_in(directory: Path) -> list[Path]:
    return sorted(p for p in directory.iterdir() if p.is_file() and p.name.endswith(ARTIFACT_SUFFIXES))


def sign_directory(directory: Path, private_key: Ed25519PrivateKey | None) -> list[Path]:
    """Write .sha256 (and .sig with a key) next to each artifact; return the files written."""
    written: list[Path] = []
    for artifact in artifacts_in(directory):
        sha256_hex = compute_file_sha256(artifact)
        checksum = artifact.with_name(artifact.name + ".sha256")
        checksum.write_text(f"{sha256_hex}  {artifact.name}\n", encoding="utf-8")
        written.append(checksum)
        if private_key is not None:
            signature = private_key.sign(build_signed_message(artifact.name, sha256_hex))
            sig_path = artifact.with_name(artifact.name + ".sig")
            sig_path.write_text(signature.hex() + "\n", encoding="utf-8")
            written.append(sig_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("artifact_dir", nargs="?", type=Path, help="directory of release artifacts")
    parser.add_argument("--keygen", action="store_true", help="print a new key pair and exit")
    parser.add_argument("--require-key", action="store_true", help=f"fail when {KEY_ENV} is not set")
    args = parser.parse_args(argv)

    if args.keygen:
        private_key = Ed25519PrivateKey.generate()
        seed = private_key.private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        print(f"{KEY_ENV}={seed.hex()}")
        print(f"LINUX_UPDATE_PUBLIC_KEY_HEX={_raw_public_hex(private_key)}")
        return 0
    if args.artifact_dir is None or not args.artifact_dir.is_dir():
        parser.error("give the directory that holds the release artifacts")

    seed_hex = os.environ.get(KEY_ENV, "").strip()
    if not seed_hex and args.require_key:
        print(f"❌ {KEY_ENV} is not set; refusing to publish unsigned release artifacts.", file=sys.stderr)
        return 1
    try:
        private_key = load_private_key(seed_hex) if seed_hex else None
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1
    if not artifacts_in(args.artifact_dir):
        print(f"❌ No Linux artifacts found in {args.artifact_dir}.", file=sys.stderr)
        return 1

    written = sign_directory(args.artifact_dir, private_key)
    for path in written:
        print(f"wrote {path.name}")
    if private_key is None:
        print(f"⚠️ {KEY_ENV} is not set: wrote checksums only, no signatures.")
    else:
        print(f"Signed with public key {_raw_public_hex(private_key)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
