#!/usr/bin/env python3
"""Render the AUR PKGBUILD and .SRCINFO for one ATBCmder Linux release.

Fills ``packaging/linux/aur/PKGBUILD.in`` with the release version and the SHA-256 of the
``ATBCmder-<version>-linux-x86_64.tar.gz`` tarball, given directly or computed from the file.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shlex
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "packaging" / "linux" / "aur" / "PKGBUILD.in"

_SCALAR_KEYS = ("pkgdesc", "pkgver", "pkgrel", "url")
_ARRAY_KEYS = ("arch", "license", "depends", "optdepends", "provides", "conflicts", "options", "source", "sha256sums")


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


def _extract_pkgbuild_fields(pkgbuild_text: str) -> tuple[str, dict[str, list[str]]]:
    """Parse scalar and array metadata fields from a rendered PKGBUILD."""
    pkgname_match = re.search(r"^pkgname=([^\s#]+)", pkgbuild_text, flags=re.MULTILINE)
    if not pkgname_match:
        raise ValueError("PKGBUILD is missing pkgname")
    pkgname = shlex.split(pkgname_match.group(1))[0]

    fields: dict[str, list[str]] = {}
    for key in _SCALAR_KEYS:
        m = re.search(rf"^{key}=(.+)$", pkgbuild_text, flags=re.MULTILINE)
        if m:
            raw_val = m.group(1).strip()
            fields[key] = shlex.split(raw_val)

    for key in _ARRAY_KEYS:
        m = re.search(rf"^{key}=\((.*?)\)", pkgbuild_text, flags=re.MULTILINE | re.DOTALL)
        if m:
            fields[key] = shlex.split(m.group(1))
    return pkgname, fields


def render_srcinfo(version: str, sha256: str, template: Path = TEMPLATE) -> str:
    """Return a makepkg-compatible ``.SRCINFO`` string derived from ``template``."""
    pkgbuild_text = render(version, sha256, template=template)
    expanded = pkgbuild_text.replace("${pkgver}", version)
    pkgname, fields = _extract_pkgbuild_fields(expanded)

    lines = [f"pkgbase = {pkgname}"]
    for key in (*_SCALAR_KEYS, *_ARRAY_KEYS):
        for val in fields.get(key, ()):
            lines.append(f"\t{key} = {val}")
    lines.append("")
    lines.append(f"pkgname = {pkgname}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version, such as 3.4.0")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sha256", help="SHA-256 of the linux-x86_64 tarball")
    source.add_argument("--tarball", type=Path, help="tarball to checksum")
    parser.add_argument("--output", type=Path, help="where to write PKGBUILD (default: stdout)")
    parser.add_argument("--srcinfo-output", type=Path, help="optional path to write .SRCINFO")
    args = parser.parse_args(argv)

    checksum = (args.sha256 or sha256_of(args.tarball)).lower()
    text = render(args.version, checksum)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)

    if args.srcinfo_output:
        srcinfo_text = render_srcinfo(args.version, checksum)
        args.srcinfo_output.parent.mkdir(parents=True, exist_ok=True)
        args.srcinfo_output.write_text(srcinfo_text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
