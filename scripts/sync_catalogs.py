#!/usr/bin/env python3
"""
Regenerate ``atbcmder.pot`` from source and bring every ``.po`` catalog in line with it.

Unlike ``msgmerge`` this never removes or rewrites an existing translation:

* ``repair_split_escapes`` fixes continuation lines where an older writer cut
  an escape sequence (``\\n``, ``\\"``) in two. GNU gettext rejects such files
  with "end-of-line within string"; the decoded values are unchanged.
* ``drop_duplicate_headers`` removes header copies appended after the first.
* ``revive_obsolete_entries`` turns an obsolete (``#~``) entry back into an
  active one, translation included, when its msgid is in the template again.
* ``obsolete_stale_entries`` marks every active entry whose msgid is no longer
  in the template as obsolete, as ``msgmerge`` does. Obsolete entries are not
  compiled into the ``.mo``. Strings translated through a variable must reach
  the template through a static ``tr()`` marker (see
  ``atbcmder/core/commands/dummy_i18n.py``).
* ``add_missing_entries`` appends template msgids that a catalog lacks, and
  fills an entry only when it is untranslated (empty, or identical to the
  msgid) and a translation is supplied.

Usage (from repo root)::

    PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.sync_catalogs
"""
from __future__ import annotations

import argparse
import re
import sys
import tempfile
from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
from scripts.extract_strings import extract_into_pot
from scripts.mine_translations import PoEntry, _decode_po_string, _wrap_row, entry_key, parse_po

LOCALE_DIR = Path("src/atbcmder/locale")
POT_PATH = LOCALE_DIR / "atbcmder.pot"

# A quoted line whose closing quote is escaped by an odd run of backslashes.
_SPLIT_ESCAPE_RE = re.compile(r'^".*(?<!\\)(?:\\\\)*\\"$')
_STRING_LINE_RE = re.compile(r'^(msgctxt|msgid|msgstr) (".*")$')


def repair_split_escapes(text: str) -> str:
    """Join string lines whose trailing escape was split onto the next line."""
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        # Keyword lines carry their string after a prefix; check the string part.
        quoted = _STRING_LINE_RE.match(line)
        candidate = quoted.group(2) if quoted else line
        while (
            _SPLIT_ESCAPE_RE.match(candidate)
            and i + 1 < len(lines)
            and lines[i + 1].startswith('"')
        ):
            # Drop this line's closing quote and the next line's opening quote.
            line = line[:-1] + lines[i + 1][1:]
            candidate = candidate[:-1] + lines[i + 1][1:]
            i += 1
        out.append(line)
        i += 1
    return "\n".join(out)


def drop_duplicate_headers(text: str) -> str:
    """Remove every header entry (``msgid ""``) after the first one.

    Readers, including :func:`parse_po` and ``msgfmt``, use the first header;
    GNU gettext rejects the later copies as duplicate message definitions.
    """
    blocks = text.split("\n\n")
    seen = False
    kept: list[str] = []
    for block in blocks:
        body = [ln for ln in block.split("\n") if ln and not ln.startswith("#")]
        is_header = len(body) >= 2 and body[0] == 'msgid ""' and body[1].startswith("msgstr ")
        if is_header and seen:
            continue
        seen = seen or is_header
        kept.append(block)
    return "\n\n".join(kept)


_OBSOLETE = "#~ "


def _block_msgid(lines: list[str], prefix: str = "") -> str | None:
    """Return the decoded key (``msgctxt\\x04msgid`` if contextual) of an entry block, or None."""
    ctx: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith(prefix + "msgctxt "):
            parts = [line[len(prefix) + len("msgctxt "):].strip()[1:-1]]
            j = i + 1
            while j < len(lines):
                cont = lines[j]
                body = cont[len(prefix):] if cont.startswith(prefix) else cont
                if not body.startswith('"'):
                    break
                parts.append(body.strip()[1:-1])
                j += 1
            ctx = _decode_po_string(parts)
            i = j
            continue
        if not line.startswith(prefix + "msgid "):
            i += 1
            continue
        parts = [line[len(prefix) + len("msgid "):].strip()[1:-1]]
        for cont in lines[i + 1:]:
            body = cont[len(prefix):] if cont.startswith(prefix) else cont
            if not body.startswith('"'):
                break
            parts.append(body.strip()[1:-1])
        return entry_key(ctx, _decode_po_string(parts))
    return None


def _is_obsolete(lines: list[str]) -> bool:
    """Return True for a block that has ``#~`` lines and no active msgid."""
    return any(ln.startswith("#~") for ln in lines) and not any(
        ln.startswith("msgid ") for ln in lines)


def obsolete_stale_entries(po_text: str, template: dict[str, PoEntry]) -> tuple[str, int]:
    """Mark active entries whose msgid is not in *template* as obsolete (``#~``).

    Reference lines (``#:``) are dropped; translator comments and flags are
    kept, as ``msgmerge`` does. Returns the new text and the number marked.
    """
    blocks = po_text.rstrip("\n").split("\n\n")
    changed = 0
    for idx, block in enumerate(blocks):
        lines = block.split("\n")
        if _is_obsolete(lines):
            continue
        msgid = _block_msgid(lines)
        if not msgid or msgid in template:
            continue  # header, or still current
        kept = []
        for line in lines:
            if line.startswith("#:"):
                continue
            kept.append(line if line.startswith("#") else _OBSOLETE + line)
        blocks[idx] = "\n".join(kept)
        changed += 1
    return "\n\n".join(blocks) + "\n", changed


def revive_obsolete_entries(po_text: str, template: dict[str, PoEntry]) -> tuple[str, int]:
    """Reactivate obsolete entries whose msgid is back in *template*.

    An active entry with the same msgid wins; the obsolete copy is then left
    alone. Returns the new text and the number revived.
    """
    blocks = po_text.rstrip("\n").split("\n\n")
    active = set(parse_po_text(po_text))
    changed = 0
    for idx, block in enumerate(blocks):
        lines = block.split("\n")
        if not _is_obsolete(lines):
            continue
        msgid = _block_msgid(lines, _OBSOLETE)
        if not msgid or msgid not in template or msgid in active:
            continue
        revived = [ln[len(_OBSOLETE):] if ln.startswith(_OBSOLETE) else ln for ln in lines]
        refs = [f"#: {loc}" for loc in template[msgid].locations]
        blocks[idx] = "\n".join(refs + revived)
        active.add(msgid)
        changed += 1
    return "\n\n".join(blocks) + "\n", changed


def _singular_entries(lines: list[str]) -> dict[str, tuple[int, int, str]]:
    """Map msgid -> (msgstr start line, end line exclusive, decoded msgstr)."""
    found: dict[str, tuple[int, int, str]] = {}
    i, n = 0, len(lines)

    def _collect(start: int, keyword: str) -> tuple[list[str], int]:
        head = lines[start][len(keyword) + 1:].strip()
        parts = [head[1:-1]]
        j = start + 1
        while j < n and lines[j].startswith('"'):
            parts.append(lines[j].strip()[1:-1])
            j += 1
        return parts, j

    while i < n:
        ctx: str | None = None
        if lines[i].startswith("msgctxt "):
            ctx_parts, i = _collect(i, "msgctxt")
            ctx = _decode_po_string(ctx_parts)
        if i >= n or not lines[i].startswith("msgid "):
            if ctx is None:
                i += 1
            continue
        id_parts, i = _collect(i, "msgid")
        if i < n and lines[i].startswith("msgstr "):
            start = i
            str_parts, i = _collect(i, "msgstr")
            found[entry_key(ctx, _decode_po_string(id_parts))] = (start, i, _decode_po_string(str_parts))
    return found


def add_missing_entries(
    po_text: str,
    template: dict[str, PoEntry],
    translations: dict[str, str],
) -> tuple[str, int]:
    """Append template msgids absent from *po_text*; fill untranslated ones.

    Returns the new text and the number of entries added or filled.
    """
    lines = po_text.split("\n")
    existing = _singular_entries(lines)
    present = set(parse_po_text(po_text))
    changed = 0

    # Fill in place, bottom-up so earlier line indexes stay valid.
    fills = []
    for msgid, (start, end, msgstr) in existing.items():
        new = translations.get(msgid)
        if msgid and new and new != msgstr and msgstr in ("", msgid):
            fills.append((start, end, new))
    for start, end, new in sorted(fills, reverse=True):
        lines[start:end] = _wrap_row("msgstr", new).split("\n")
        changed += 1

    text = "\n".join(lines).rstrip("\n")
    for key, entry in template.items():
        if not key or key in present:
            continue
        block = [f"#: {loc}" for loc in entry.locations]
        if entry.msgctxt is not None:
            block.append(_wrap_row("msgctxt", entry.msgctxt))
        block.append(_wrap_row("msgid", entry.msgid))
        if entry.msgid_plural is not None:
            block.append(_wrap_row("msgid_plural", entry.msgid_plural))
            block += ['msgstr[0] ""', 'msgstr[1] ""']
        else:
            block.append(_wrap_row("msgstr", translations.get(key, "")))
        text += "\n\n" + "\n".join(block)
        changed += 1
    return text + "\n", changed


def parse_po_text(text: str) -> dict[str, PoEntry]:
    """Parse PO *text* (including plural entries) via :func:`parse_po`."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "catalog.po"
        path.write_text(text, encoding="utf-8")
        return parse_po(path)


def sync_catalog(po_path: Path, template: dict[str, PoEntry],
                 translations: dict[str, str] | None = None) -> int:
    """Repair, merge and recompile one catalog. Returns entries added or filled."""
    text = drop_duplicate_headers(repair_split_escapes(po_path.read_text(encoding="utf-8")))
    text, revived = revive_obsolete_entries(text, template)
    text, _ = obsolete_stale_entries(text, template)
    text, changed = add_missing_entries(text, template, translations or {})
    changed += revived
    po_path.write_text(text, encoding="utf-8")
    compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sync_catalogs", description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", default="src/atbcmder")
    parser.add_argument("--skip-pot", action="store_true",
                        help="Do not regenerate the template; merge the committed one.")
    args = parser.parse_args(argv)

    if not args.skip_pot:
        count = extract_into_pot(source=args.source, output=str(POT_PATH))
        print(f"[pot     ] {count} msgids")
    template = parse_po(POT_PATH)
    template.pop("", None)
    for po_path in sorted(LOCALE_DIR.glob("*/LC_MESSAGES/atbcmder.po")):
        changed = sync_catalog(po_path, template)
        print(f"[{po_path.parts[-3]:8}] added {changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
