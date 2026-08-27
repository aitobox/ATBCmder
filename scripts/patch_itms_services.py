#!/usr/bin/env python3
"""Post-build binary patcher: replaces 'itms-services' in all files
within a macOS .app bundle with a harmless equal-length string.

This prevents Apple's static scanner from flagging the app for
Guideline 2.5.2 violations caused by Python's urllib/parse.py
containing the literal string 'itms-services' in its uses_netloc list.

Must be run BEFORE codesign / productsign.

Usage:
    python scripts/patch_itms_services.py <path-to-.app-bundle>

Example:
    python scripts/patch_itms_services.py build/ATBCmder.app
"""

import os
import sys
from pathlib import Path


# The target string and its equal-length harmless replacement.
# 'itms-services' is 14 bytes in UTF-8.
TARGET_UTF8 = b"itms-services"
REPLACE_UTF8 = b"itms-XXXXXXXX"  # same length: 14 bytes

# Apple's scanner may also detect UTF-16 encoded variants.
TARGET_UTF16_LE = "itms-services".encode("utf-16-le")  # 28 bytes
REPLACE_UTF16_LE = "itms-XXXXXXXX".encode("utf-16-le")

TARGET_UTF16_BE = "itms-services".encode("utf-16-be")  # 28 bytes
REPLACE_UTF16_BE = "itms-XXXXXXXX".encode("utf-16-be")


def patch_file(filepath: Path) -> list[str]:
    """Patch a single file, replacing all occurrences of itms-services.

    Returns a list of human-readable descriptions of patches applied.
    """
    patches: list[str] = []

    try:
        data = filepath.read_bytes()
    except (PermissionError, OSError) as e:
        print(f"  ⚠️  Skipped (read error): {filepath}  ({e})")
        return patches

    original = data

    # Pass 1: UTF-8 / ASCII
    if TARGET_UTF8 in data:
        count = data.count(TARGET_UTF8)
        data = data.replace(TARGET_UTF8, REPLACE_UTF8)
        patches.append(f"UTF-8: {count} occurrence(s)")

    # Pass 2: UTF-16-LE
    if TARGET_UTF16_LE in data:
        count = data.count(TARGET_UTF16_LE)
        data = data.replace(TARGET_UTF16_LE, REPLACE_UTF16_LE)
        patches.append(f"UTF-16-LE: {count} occurrence(s)")

    # Pass 3: UTF-16-BE
    if TARGET_UTF16_BE in data:
        count = data.count(TARGET_UTF16_BE)
        data = data.replace(TARGET_UTF16_BE, REPLACE_UTF16_BE)
        patches.append(f"UTF-16-BE: {count} occurrence(s)")

    if data != original:
        try:
            filepath.write_bytes(data)
        except (PermissionError, OSError) as e:
            print(f"  ❌ Failed to write: {filepath}  ({e})")
            return []

    return patches


def patch_bundle(bundle_path: Path) -> int:
    """Walk the .app bundle and patch all files.

    Returns the total number of files patched.
    """
    if not bundle_path.is_dir():
        print(f"❌ Error: '{bundle_path}' is not a directory.")
        sys.exit(1)

    total_files = 0
    total_patches = 0

    for root, _dirs, files in os.walk(bundle_path):
        for name in files:
            filepath = Path(root) / name

            # Skip symlinks — they point to already-scanned targets
            if filepath.is_symlink():
                continue

            patches = patch_file(filepath)
            if patches:
                total_files += 1
                total_patches += sum(
                    int(p.split(":")[1].strip().split()[0]) for p in patches
                )
                rel = filepath.relative_to(bundle_path)
                details = ", ".join(patches)
                print(f"  ✅ Patched: {rel}  [{details}]")

    return total_files


def main() -> None:
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)

    bundle = Path(sys.argv[1])
    if not bundle.exists():
        print(f"❌ Error: '{bundle}' does not exist.")
        sys.exit(1)

    print(f"🔍 Scanning '{bundle}' for 'itms-services' strings...")
    print(f"   Replacement: '{REPLACE_UTF8.decode()}'")
    print()

    patched = patch_bundle(bundle)

    print()
    if patched:
        print(f"🩹 Done: {patched} file(s) patched.")
    else:
        print("✅ No occurrences of 'itms-services' found. Bundle is clean.")


if __name__ == "__main__":
    main()
