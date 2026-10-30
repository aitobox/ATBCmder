"""Fix PO file syntax errors using polib to parse + re-serialize.

Handles the case where msgstr continuation lines end with \\\\\" (escaped backslash
immediately before the closing quote), which causes msgfmt to treat it as an
escaped quote and report 'end-of-line within string'.

Uses polib to correctly parse the raw msgstr values and re-write the file with
proper line-wrapping.
"""

from __future__ import annotations
import subprocess
import sys
from pathlib import Path

try:
    import polib
except ImportError:
    print("polib not available. Run: pip install polib", file=sys.stderr)
    sys.exit(1)


def has_syntax_errors(po_path: Path) -> bool:
    result = subprocess.run(
        ["msgfmt", "--check-format", "-o", "/dev/null", str(po_path)],
        capture_output=True, text=True,
    )
    return result.returncode != 0


def get_error_summary(po_path: Path) -> str:
    result = subprocess.run(
        ["msgfmt", "--check-format", "-o", "/dev/null", str(po_path)],
        capture_output=True, text=True,
    )
    return result.stderr.strip()


def fix_po_file(po_path: Path) -> bool:
    """Re-parse and re-serialize the PO file using polib, fixing line-wrap syntax errors."""
    # polib can often parse even slightly malformed files
    po = polib.pofile(str(po_path), wrapwidth=76)
    # Write it back — polib uses its own wrapping algorithm which avoids the \" edge case
    po.save(str(po_path))
    return True


def main() -> None:
    locales_dir = Path("src/atbcmder/locale")
    problem_langs = ["ca", "hr", "it"]

    for lang in problem_langs:
        po_path = locales_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"SKIP {lang}: file not found")
            continue

        if not has_syntax_errors(po_path):
            print(f"OK {lang}: no syntax errors")
            continue

        print(f"Fixing {lang}...")
        errors_before = get_error_summary(po_path)
        print(f"  Errors before: {errors_before[:200]}")

        fix_po_file(po_path)

        if has_syntax_errors(po_path):
            errors_after = get_error_summary(po_path)
            print(f"  PARTIAL {lang}: errors remain after polib fix:")
            print(f"  {errors_after[:300]}")
            # Try manual line-reflow fallback
            _manual_fix(po_path)
            if not has_syntax_errors(po_path):
                print(f"  FIXED {lang} via manual reflow")
            else:
                print(f"  FAILED {lang}: cannot auto-fix")
        else:
            print(f"  FIXED {lang}: syntax errors resolved")


def _manual_fix(po_path: Path) -> None:
    """Manual fallback: merge continuation lines broken by trailing \\\\\"."""
    content = po_path.read_text(encoding="utf-8")
    lines = content.splitlines(keepends=True)
    fixed: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.rstrip("\n\r")
        # Detect: line is a PO string fragment ending with \\\" (backslash + quote) 
        # meaning the quote is escaped and does NOT close the string
        # In the file: the actual chars are: \\ + \" at end -> len-2 and len-1 are \\ and "
        if (
            stripped.startswith('"')
            and len(stripped) >= 3
            and stripped[-1] == '"'
            and stripped[-2] == '\\'
            and (len(stripped) < 4 or stripped[-3] != '\\')  # not \\\\\"  
            and i + 1 < len(lines)
            and lines[i + 1].startswith('"')
        ):
            # Merge this line with the next: drop current closing " and next opening "
            next_line = lines[i + 1].rstrip("\n\r")
            if next_line.startswith('""'):
                # Empty continuation — skip it
                fixed.append(line)
                i += 2
                continue
            merged = stripped[:-1] + next_line[1:] + "\n"
            fixed.append(merged)
            i += 2
            continue
        fixed.append(line)
        i += 1
    po_path.write_text("".join(fixed), encoding="utf-8")


if __name__ == "__main__":
    main()
