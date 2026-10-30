"""Fix PO file syntax errors across ALL locale files.

Approach: use polib to re-parse and re-serialize each file.
polib handles escaped quotes correctly and re-wraps lines safely.
Falls back to a line-level manual fixer for files polib itself cannot parse.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path


def msgfmt_ok(po_path: Path) -> bool:
    r = subprocess.run(
        ["msgfmt", "--check-format", "-o", "/dev/null", str(po_path)],
        capture_output=True, text=True,
    )
    return r.returncode == 0


def fix_with_polib(po_path: Path) -> bool:
    """Try to re-serialize via polib (handles most cases)."""
    try:
        import polib
        po = polib.pofile(str(po_path), wrapwidth=76)
        po.save(str(po_path))
        return True
    except Exception:
        return False


def fix_with_raw_reflow(po_path: Path) -> None:
    """Manual fallback: fix trailing-backslash-before-closing-quote issues.

    The problematic pattern in PO files is a msgstr line like:
        "...text \\"
        ""continuation..."
    where the first line's closing " is actually escaped by the preceding \\,
    so gettext sees it as an unterminated string.

    Fix: merge the two continuation lines.
    """
    text = po_path.read_text(encoding="utf-8", errors="replace")
    # Pattern: a PO string line ending with \\" followed by a newline + another string line
    # We merge them: drop trailing \\" + opening " of next line
    # Only merge if the \\ itself is not escaped (i.e. not \\\\")
    fixed = re.sub(
        r'((?<=[^\\])|(?<=^))(\\")(\n")',  # ends with unescaped \"  then newline + "
        lambda m: m.group(2)[:-1],         # keep content, drop the quote + newline + "
        text,
        flags=re.MULTILINE,
    )
    # Simpler pattern: line is exactly `"...\\"` (ends with backslash-quote)
    # followed by `"` on next line
    fixed2 = re.sub(
        r'(^".*[^\\]\\")(\n")',
        lambda m: m.group(1)[:-1],  # remove the \" at end and the next "
        fixed,
        flags=re.MULTILINE,
    )
    if fixed2 != text:
        po_path.write_text(fixed2, encoding="utf-8")


def fix_po_file_raw(po_path: Path) -> bool:
    """Raw text fixer: handle the backslash-before-closing-quote bug."""
    content = po_path.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines(keepends=True)
    result: list[str] = []
    i = 0
    changed = False
    while i < len(lines):
        line = lines[i]
        stripped = line.rstrip("\r\n")
        # A string continuation line that ends with \" (unescaped backslash + quote)
        # which means the closing " is actually escaped and the string is open
        if (
            stripped.startswith('"')
            and stripped.endswith('\\"')
            and not stripped.endswith('\\\\"')  # skip \\\" which IS properly closed
            and i + 1 < len(lines)
            and lines[i + 1].startswith('"')
        ):
            next_stripped = lines[i + 1].rstrip("\r\n")
            # Merge: current line (without closing \") + next line (without opening ")
            merged = stripped[:-1] + next_stripped[1:] + "\n"
            result.append(merged)
            i += 2
            changed = True
            continue
        result.append(line)
        i += 1

    if changed:
        po_path.write_text("".join(result), encoding="utf-8")
    return changed


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    po_files = sorted(locale_dir.glob("*/LC_MESSAGES/atbcmder.po"))
    po_files += sorted(locale_dir.glob("*@*/LC_MESSAGES/atbcmder.po"))

    fixed_count = 0
    already_ok = 0
    failed: list[str] = []

    for po_path in po_files:
        lang = po_path.parent.parent.name
        if msgfmt_ok(po_path):
            already_ok += 1
            continue

        print(f"Fixing {lang} ...", end=" ", flush=True)

        # Strategy 1: polib round-trip
        fix_with_polib(po_path)
        if msgfmt_ok(po_path):
            print("✓ (polib)")
            fixed_count += 1
            continue

        # Strategy 2: raw line-level merge
        fix_po_file_raw(po_path)
        if msgfmt_ok(po_path):
            print("✓ (raw reflow)")
            fixed_count += 1
            continue

        # Strategy 3: try multiple rounds of raw reflow
        for _attempt in range(5):
            if not fix_po_file_raw(po_path):
                break
            if msgfmt_ok(po_path):
                print(f"✓ (raw reflow ×{_attempt + 2})")
                fixed_count += 1
                break
        else:
            pass

        if not msgfmt_ok(po_path):
            print("✗ FAILED")
            failed.append(lang)

    print(f"\n=== Summary ===")
    print(f"Already OK: {already_ok}")
    print(f"Fixed:      {fixed_count}")
    print(f"Failed:     {len(failed)} {failed}")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
