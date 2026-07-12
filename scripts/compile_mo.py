"""
Compile gettext .po catalogs into .mo files.

Pure-Python implementation that parses .po files (reusing the parser
from :mod:`dcpyapp.scripts.mine_translations`) and writes binary .mo
files in the format documented in the GNU gettext manual (the same
format the C tool ``msgfmt`` produces). The output is loadable by
:func:`gettext.translation` and used at runtime by
:mod:`dcpyapp.core.i18n`.

Usage (from repo root)::

    PYTHONPATH=. conda run -n ATBDoubleCMD python -m dcpyapp.scripts.compile_mo \\
        --locale-dir dcpyapp/locale \\
        --domain dcpyapp \\
        --languages zh_CN de fr

If ``--languages`` is omitted, every ``<lang>/LC_MESSAGES/<domain>.po``
file found under *locale-dir* is compiled.
"""
from __future__ import annotations

import argparse
import array
import os
import struct
import sys
from pathlib import Path
from typing import Iterable

from dcpyapp.scripts.mine_translations import parse_po


# ---------------------------------------------------------------------------
# .mo writer
# ---------------------------------------------------------------------------

# Reference: GNU gettext .mo binary format.
#
# Header (7 32-bit integers, big-endian):
#   magic         = 0x950412de
#   version       = 0
#   nstrings      = number of (msgid, msgstr) pairs (excludes header)
#   orig_offset   = offset of the table of original-string descriptors
#   trans_offset  = offset of the table of translation-string descriptors
#   hashsize      = 0 (we don't emit a hash table)
#   hashoffset    = 0
#
# Each descriptor is two 32-bit ints: (length, offset).
# Strings are NUL-terminated. The header entry (empty msgid) MUST come
# first and its msgstr is the .mo metadata block.

_MAGIC = 0x950412DE


def _encode_strings(strings: list[tuple[bytes, bytes]]) -> bytes:
    """Encode a list of ``(msgid_bytes, msgstr_bytes)`` pairs into a .mo
    binary blob. The first pair MUST be the header (msgid = b"")."""
    n = len(strings)

    # Compute offsets. Layout:
    #   header (28 bytes)
    #   orig descriptors (n * 8)
    #   trans descriptors (n * 8)
    #   orig strings (NUL-terminated)
    #   trans strings (NUL-terminated)
    header_size = 7 * 4
    orig_descs_offset = header_size
    trans_descs_offset = orig_descs_offset + n * 8
    orig_strings_offset = trans_descs_offset + n * 8

    # Precompute offsets for every original string (length + 1 NUL byte).
    orig_offsets = []
    pos = orig_strings_offset
    for msgid, _ in strings:
        orig_offsets.append(pos)
        pos += len(msgid) + 1
    trans_strings_offset = pos
    trans_offsets = []
    for _, msgstr in strings:
        trans_offsets.append(pos)
        pos += len(msgstr) + 1

    buf = bytearray()

    # Header
    buf.extend(struct.pack(">IIIIIII", _MAGIC, 0, n,
                            orig_descs_offset, trans_descs_offset, 0, 0))

    # Original-string descriptors
    for (msgid, _), offset in zip(strings, orig_offsets):
        buf.extend(struct.pack(">II", len(msgid), offset))
    # Translation-string descriptors
    for (_, msgstr), offset in zip(strings, trans_offsets):
        buf.extend(struct.pack(">II", len(msgstr), offset))

    # Original strings
    for msgid, _ in strings:
        buf.extend(msgid)
        buf.append(0)
    # Translation strings
    for _, msgstr in strings:
        buf.extend(msgstr)
        buf.append(0)

    return bytes(buf)


def compile_po_to_mo(po_path: str | os.PathLike, mo_path: str | os.PathLike) -> int:
    """Compile the .po file at *po_path* into a .mo file at *mo_path*.

    Returns the number of (msgid, msgstr) pairs written, including the
    header. Entries with an empty msgstr are skipped unless they are the
    header itself (which is always written so metadata is preserved).
    """
    entries = parse_po(po_path)

    # Build (msgid, msgstr) pairs. The header (empty msgid) goes first.
    pairs: list[tuple[bytes, bytes]] = []
    # Header block: parse_po returns it under key "" if present.
    header = entries.pop("", None)
    if header is not None and header.msgstr:
        pairs.append((b"", header.msgstr.encode("utf-8")))
    else:
        # Emit a minimal valid header so the .mo is loadable.
        pairs.append((b"", (
            "Project-Id-Version: dcpyapp 1.0\n"
            "Content-Type: text/plain; charset=UTF-8\n"
            "Content-Transfer-Encoding: 8bit\n"
            "MIME-Version: 1.0\n"
        ).encode("utf-8")))

    # Sort remaining entries by msgid (gettext expects this for the
    # binary-search lookup of original strings).
    sorted_keys = sorted(entries.keys())

    for key in sorted_keys:
        entry = entries[key]
        # Skip entries without translation.
        if entry.msgid_plural is not None:
            # Plural: GNU MO format stores msgid as "singular\x00plural"
            # and msgstr as "form0\x00form1\x00...".
            plural_strs = [s for s in entry.msgstr_plural if s]
            if not plural_strs:
                continue
            # Pad missing plural slots with empty strings.
            while len(plural_strs) < 2:
                plural_strs.append("")
            combined_msgid = (entry.msgid + "\x00" + entry.msgid_plural).encode("utf-8")
            combined_msgstr = b"\x00".join(s.encode("utf-8") for s in plural_strs)
            pairs.append((combined_msgid, combined_msgstr))
        else:
            if not entry.msgstr:
                continue
            pairs.append((entry.msgid.encode("utf-8"), entry.msgstr.encode("utf-8")))

    # The MO format requires msgids to be sorted (it binary-searches). The
    # header (empty msgid) is also part of the sorted set when sorted
    # alone — and we already put it first; ensure it's there-only-once.
    # Per spec, the table of original strings must be sorted such that the
    # empty header string ends up first. We built the list with header
    # first; the remaining entries are still sorted by key (which may put
    # a duplicate "" first if upstream header had ambiguous data, but we
    # removed its key above). Confirm header is still first.
    # (We don't re-sort the whole list because the header intentionally
    # stays as pair[0].)
    blob = _encode_strings(pairs)
    mo_path = Path(mo_path)
    mo_path.parent.mkdir(parents=True, exist_ok=True)
    mo_path.write_bytes(blob)
    return len(pairs)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def discover_po_files(locale_dir: str | os.PathLike, domain: str = "dcpyapp") -> list[Path]:
    """Return all ``<locale_dir>/<lang>/LC_MESSAGES/<domain>.po`` paths."""
    out = []
    for lang_dir in Path(locale_dir).iterdir():
        if not lang_dir.is_dir():
            continue
        po = lang_dir / "LC_MESSAGES" / f"{domain}.po"
        if po.is_file():
            out.append(po)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="compile_mo",
        description="Compile gettext .po catalogs into .mo binaries.",
    )
    parser.add_argument("--locale-dir", default="dcpyapp/locale",
                        help="Locale root (default: dcpyapp/locale)")
    parser.add_argument("--domain", default="dcpyapp",
                        help="Text domain (default: dcpyapp)")
    parser.add_argument("--languages", nargs="*", default=None,
                        help="Specific language codes; default: all found")
    args = parser.parse_args(argv)

    if args.languages:
        targets = [Path(args.locale_dir) / lang / "LC_MESSAGES" / f"{args.domain}.po"
                   for lang in args.languages]
        targets = [t for t in targets if t.is_file()]
        if not targets:
            sys.stderr.write(f"error: no .po files found for languages {args.languages}\n")
            return 2
    else:
        targets = discover_po_files(args.locale_dir, args.domain)

    total = 0
    for po in targets:
        mo = po.with_suffix(".mo")
        n = compile_po_to_mo(po, mo)
        total += 1
        print(f"  {po}: compiled {n} entries -> {mo}")

    print(f"compile_mo: compiled {total} .mo files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())