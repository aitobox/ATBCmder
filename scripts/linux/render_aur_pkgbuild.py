#!/usr/bin/env python3
"""Render the AUR PKGBUILD for one ATBCmder Linux release.

Fills ``packaging/linux/aur/PKGBUILD.in`` with the release version and the SHA-256 of the
``ATBCmder-<version>-linux-x86_64.tar.gz`` tarball, given directly or computed from the file.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "packaging" / "linux" / "aur" / "PKGBUILD.in"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def render(version: str, sha256: str, template: Path = TEMPLATE) -> str:
    """Return the PKGBUILD text for ``version`` with the tarball checksum ``sha256``."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"version must look like 1.2.3, got {version!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("sha256 must be 64 lowercase hex digits")
    text = template.read_text(encoding="utf-8")
    return text.replace("@PKGVER@", version).replace("@SHA256@", sha256)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version, such as 3.4.0")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sha256", help="SHA-256 of the linux-x86_64 tarball")
    source.add_argument("--tarball", type=Path, help="tarball to checksum")
    parser.add_argument("--output", type=Path, help="where to write PKGBUILD (default: stdout)")
    args = parser.parse_args(argv)

    checksum = args.sha256 or sha256_of(args.tarball)
    text = render(args.version, checksum.lower())
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
