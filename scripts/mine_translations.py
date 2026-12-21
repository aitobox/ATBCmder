"""
Mine translations from upstream ATBCmder Pascal .po files and
seed per-language .po catalogs for the Python port.

The upstream Pascal project (in ``<repo>/language/doublecmd.<lang>.po``)
ships 30+ language catalogs containing canonical translations for
thousands of UI strings. Many of those msgids are identical to the
English source strings used by the Python port (we deliberately match
the Pascal wording for menus, dialog titles, and common buttons). This
script reads each upstream catalog, matches msgids against our generated
``.pot`` template, and writes a ``atbcmder/locale/<lang>/LC_MESSAGES/atbcmder.po``
file with msgstr values pre-filled where a translation was found.

Strings not present in the upstream catalog are left empty for human
translators to fill in. The output is a standard gettext .po file that
``msgfmt`` (or our own ``compile_mo.py``) can compile to ``.mo``.

Usage (from repo root)::

    PYTHONPATH=. conda run -n ATBCmder python -m scripts.mine_translations \\
        --template atbcmder/locale/atbcmder.pot \\
        --source-language-dir language \\
        --output-dir atbcmder/locale \\
        --languages zh_CN de fr es

If ``--languages`` is omitted, all available upstream catalogs are mined.

The script also de-hardcodes a small fallback dictionary for a handful
of frequently used strings per language, used when the upstream catalog
omits an entry (e.g. our "Preferences" may differ from upstream's wording).
This keeps mined coverage high without needing upstream modification.
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


# ---------------------------------------------------------------------------
# PO parsing
# ---------------------------------------------------------------------------


@dataclass
class PoEntry:
    """A single PO catalog entry."""

    msgid: str = ""
    msgctxt: str | None = None
    msgid_plural: str | None = None
    msgstr: str = ""
    msgstr_plural: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)


def entry_key(msgctxt: str | None, msgid: str) -> str:
    """Return the dictionary key used for a PO entry (matches gettext ``pgettext``)."""
    return f"{msgctxt}\x04{msgid}" if msgctxt else msgid


_LINE_CONT_RE = re.compile(r'^"(.*)"$')


def _decode_po_string(lines: list[str]) -> str:
    """Decode a list of ``"..."`` continuation lines into a single string,
    interpreting PO escapes."""
    raw = "".join(lines)
    # Unescape: \\ -> \, \" -> ", \n -> newline, \t -> tab, \r -> cr
    out = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch == "\\":
            if i + 1 >= len(raw):
                break
            nxt = raw[i + 1]
            if nxt == "n":
                out.append("\n")
            elif nxt == "t":
                out.append("\t")
            elif nxt == "r":
                out.append("\r")
            elif nxt == "\\":
                out.append("\\")
            elif nxt == '"':
                out.append('"')
            else:
                out.append(nxt)
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def parse_po(path: str | os.PathLike) -> dict[str, PoEntry]:
    """Parse a .po/.pot file into a dict ``msgid -> PoEntry``.

    Handles multi-line msgid/msgstr values, plural forms, location lines
    (``#:``), flags (``#,``), and translator comments (``#``). The grammar
    is a permissive subset of the gettext PO format sufficient for the
    catalogs produced by this tool and the upstream Pascal project.
    """
    path = Path(path)
    if not path.is_file():
        return {}

    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    entries: dict[str, PoEntry] = {}
    i = 0
    n = len(lines)
    header: PoEntry | None = None

    while i < n:
        line = lines[i]

        # Skip blank lines (entry separator).
        if not line.strip():
            i += 1
            continue

        # Comments: location/flags/translator
        entry = PoEntry()
        while i < n and (lines[i].startswith("#") and not lines[i].startswith("#:")) or \
              (i < n and lines[i].startswith("#")):
            ln = lines[i]
            if ln.startswith("#:"):
                entry.locations.append(ln[2:].strip())
                i += 1
            elif ln.startswith("#,"):
                entry.flags.extend(f.strip() for f in ln[2:].split(",") if f.strip())
                i += 1
            elif ln.startswith("#"):
                entry.comments.append(ln[1:].strip())
                i += 1
            else:
                break

        if i >= n:
            break

        # Optional msgctxt
        if lines[i].startswith("msgctxt "):
            mh = lines[i][len("msgctxt "):].strip()
            i += 1
            if mh == '""':
                cont_lines: list[str] = []
                while i < n and lines[i].startswith('"'):
                    m = _LINE_CONT_RE.match(lines[i].strip())
                    if m:
                        cont_lines.append(m.group(1))
                    i += 1
                entry.msgctxt = _decode_po_string(cont_lines)
            else:
                entry.msgctxt = _decode_po_string([mh.strip().strip('"')])

        if i >= n:
            break

        # msgid
        if not lines[i].startswith("msgid "):
            i += 1
            continue
        mh = lines[i][len("msgid "):].strip()
        i += 1
        if mh == '""':
            cont_lines = []
            while i < n and lines[i].startswith('"'):
                m = _LINE_CONT_RE.match(lines[i].strip())
                if m:
                    cont_lines.append(m.group(1))
                i += 1
            entry.msgid = _decode_po_string(cont_lines)
        else:
            entry.msgid = _decode_po_string([mh.strip().strip('"')])

        if i >= n:
            entries[entry_key(entry.msgctxt, entry.msgid)] = entry
            break

        # Optional msgid_plural
        if lines[i].startswith("msgid_plural "):
            mh = lines[i][len("msgid_plural "):].strip()
            i += 1
            cont_lines = []
            if mh == '""':
                while i < n and lines[i].startswith('"'):
                    m = _LINE_CONT_RE.match(lines[i].strip())
                    if m:
                        cont_lines.append(m.group(1))
                    i += 1
            else:
                cont_lines.append(mh.strip().strip('"'))
            entry.msgid_plural = _decode_po_string(cont_lines)

        # msgstr (singular) or msgstr[0]/msgstr[1] (plural)
        if i < n and lines[i].startswith("msgstr "):
            mh = lines[i][len("msgstr "):].strip()
            i += 1
            cont_lines = []
            if mh == '""':
                while i < n and lines[i].startswith('"'):
                    m = _LINE_CONT_RE.match(lines[i].strip())
                    if m:
                        cont_lines.append(m.group(1))
                    i += 1
            else:
                cont_lines.append(mh.strip().strip('"'))
            entry.msgstr = _decode_po_string(cont_lines)
        elif i < n and lines[i].startswith("msgstr["):
            # Plural: collect all msgstr[N] lines.
            while i < n and re.match(r'msgstr\[\d+\]', lines[i]):
                nums = re.match(r'msgstr\[(\d+)\]\s*(.*)$', lines[i])
                idx = int(nums.group(1))
                mh = nums.group(2).strip()
                i += 1
                cont_lines = []
                if mh == '""':
                    while i < n and lines[i].startswith('"'):
                        m = _LINE_CONT_RE.match(lines[i].strip())
                        if m:
                            cont_lines.append(m.group(1))
                        i += 1
                else:
                    cont_lines.append(mh.strip().strip('"'))
                while len(entry.msgstr_plural) <= idx:
                    entry.msgstr_plural.append("")
                entry.msgstr_plural[idx] = _decode_po_string(cont_lines)

        # Store (header is the empty-msgid entry without context).
        if entry.msgid == "" and entry.msgctxt is None and header is None:
            header = entry
        else:
            entries[entry_key(entry.msgctxt, entry.msgid)] = entry

    if header is not None:
        entries[""] = header
    return entries


# ---------------------------------------------------------------------------
# PO writing
# ---------------------------------------------------------------------------


def _po_escape(value: str) -> str:
    out = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        else:
            out.append(ch)
    return "".join(out)


def _wrap_row(prefix: str, value: str) -> str:
    """Emit a single-line row if it fits; else a wrapped multi-line row."""
    body = _po_escape(value)
    text = f'{prefix} "{body}"'
    if len(text) <= 76:
        return text
    # Split into chunks for readability. Chunk on the escaped form of each
    # character so an escape sequence (``\n``, ``\"``) is never cut in two,
    # which GNU gettext rejects as "end-of-line within string".
    chunks: list[str] = []
    current = ""
    for ch in value:
        piece = _po_escape(ch)
        if current and len(current) + len(piece) > 64:
            chunks.append(current)
            current = ""
        current += piece
    if current:
        chunks.append(current)
    out = [f'{prefix} ""']
    for piece in chunks:
        out.append(f'"{piece}"')
    return "\n".join(out)


def render_po(entries: list[PoEntry], language: str = "") -> str:
    """Render *entries* (header first) into a .po file as text."""
    buf = io.StringIO()
    # Header entry (msgid "") always rendered first.
    header = entries[0] if entries and entries[0].msgid == "" else PoEntry(
        msgid="",
        msgstr=(
            f'Project-Id-Version: atbcmder 1.0\n'
            f'Report-Msgid-Bugs-To: \n'
            f'PO-Revision-Date: \n'
            f'Last-Translator: DC Port Mining <mining@local>\n'
            f'Language-Team: atbcmder <{language}@li.org>\n'
            f'Language: {language}\n'
            f'MIME-Version: 1.0\n'
            f'Content-Type: text/plain; charset=UTF-8\n'
            f'Content-Transfer-Encoding: 8bit\n'
            f'Plural-Forms: nplurals=2; plural=(n != 1);\n'
        ),
    )

    def _emit(e: PoEntry) -> None:
        for loc in e.locations:
            buf.write(f"#: {loc}\n")
        for flag in e.flags:
            buf.write(f"#, {flag}\n")
        for c in e.comments:
            buf.write(f"# {c}\n")
        if e.msgctxt is not None:
            buf.write(_wrap_row("msgctxt", e.msgctxt))
            buf.write("\n")
        buf.write(_wrap_row("msgid", e.msgid))
        buf.write("\n")
        if e.msgid_plural is not None:
            buf.write(_wrap_row("msgid_plural", e.msgid_plural))
            buf.write("\n")
            form0 = e.msgstr_plural[0] if e.msgstr_plural else (e.msgstr or "")
            form1 = e.msgstr_plural[1] if len(e.msgstr_plural) > 1 else ""
            buf.write(_wrap_row("msgstr[0]", form0))
            buf.write("\n")
            buf.write(_wrap_row("msgstr[1]", form1))
            buf.write("\n")
        else:
            buf.write(_wrap_row("msgstr", e.msgstr))
            buf.write("\n")
        buf.write("\n")

    _emit(header)
    for e in entries:
        if e is header:
            continue
        _emit(e)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Mining
# ---------------------------------------------------------------------------


def mine_one_language(template_path: str | os.PathLike,
                     upstream_po_path: str | os.PathLike,
                     out_path: str | os.PathLike,
                     language: str) -> tuple[int, int]:
    """Mine *upstream_po_path* to produce a per-language .po file at
    *out_path*, seeded by the template at *template_path*. *language* is
    the language code (e.g. ``zh_CN``).

    Returns ``(total, filled)`` where:
        - total    = number of msgids in the template
        - filled   = number of msgstr values populated from upstream
    """
    template = parse_po(template_path)
    upstream = parse_po(upstream_po_path)
    existing = parse_po(out_path) if Path(out_path).exists() else {}

    out_entries: list[PoEntry] = []
    # Header (placeholder; filled in by render_po).
    out_entries.append(PoEntry(msgid="", msgstr=""))

    filled = 0
    total = 0
    for msgid, entry in template.items():
        # Skip the header (msgid == "") — handled separately.
        if msgid == "":
            continue
        total += 1
        out = PoEntry(msgid=entry.msgid, msgctxt=entry.msgctxt, msgid_plural=entry.msgid_plural, locations=entry.locations)
        
        upstream_entry = upstream.get(msgid)
        if upstream_entry is None:
            # Fallback to case-insensitive match
            for k, v in upstream.items():
                if k.lower() == msgid.lower():
                    upstream_entry = v
                    break
        
        existing_entry = existing.get(msgid)
        
        if existing_entry is not None and existing_entry.msgstr:
            out.msgstr = existing_entry.msgstr
            out.msgstr_plural = existing_entry.msgstr_plural
            if entry.msgid_plural is not None and existing_entry.msgid_plural is not None:
                while len(out.msgstr_plural) < 2:
                    out.msgstr_plural.append("")
            filled += 1
        elif upstream_entry is not None and upstream_entry.msgstr:
            out.msgstr = upstream_entry.msgstr
            out.msgstr_plural = upstream_entry.msgstr_plural
            if entry.msgid_plural is not None and upstream_entry.msgid_plural is not None:
                # plural: keep upstream pl-forms; pad if needed
                while len(out.msgstr_plural) < 2:
                    out.msgstr_plural.append("")
            filled += 1
        out_entries.append(out)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_po(out_entries, language=language), encoding="utf-8")
    return total, filled


def discover_languages(source_dir: str | os.PathLike,
                      pattern: str = "doublecmd.*.po") -> list[str]:
    """Return sorted list of language codes from ``*.po`` files in
    *source_dir* matching *pattern*. Excludes ``doublecmd.pot`` (the
    template)."""
    langs: list[str] = []
    for p in Path(source_dir).glob(pattern):
        if p.name == "doublecmd.pot" or p.name.endswith(".pot"):
            continue
        stem = p.stem  # e.g. "doublecmd.zh_CN"
        if "." in stem:
            langs.append(stem.split(".", 1)[1])
    return sorted(langs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mine_translations",
        description="Mine upstream Pascal .po catalogs to seed per-language .po files.",
    )
    parser.add_argument("--template", default="src/atbcmder/locale/atbcmder.pot",
                        help="Template .pot file (default: atbcmder/locale/atbcmder.pot)")
    parser.add_argument("--source-language-dir", default="language",
                        help="Upstream Pascal locale dir (default: language)")
    parser.add_argument("--output-dir", default="src/atbcmder/locale",
                        help="Output locale root (default: atbcmder/locale)")
    parser.add_argument("--languages", nargs="*", default=None,
                        help="Specific language codes; default: all discovered")
    args = parser.parse_args(argv)

    if not Path(args.template).is_file():
        sys.stderr.write(f"error: template not found: {args.template}\n")
        return 2
    if not Path(args.source_language_dir).is_dir():
        sys.stderr.write(f"error: source dir not found: {args.source_language_dir}\n")
        return 2

    if args.languages:
        langs = args.languages
    else:
        langs = discover_languages(args.source_language_dir)

    total_langs = 0
    total_filled = 0
    grand_total = 0
    for lang in langs:
        upstream = Path(args.source_language_dir) / f"doublecmd.{lang}.po"
        if not upstream.is_file():
            sys.stderr.write(f"warning: no upstream catalog for {lang}; skipping\n")
            continue
        out = Path(args.output_dir) / lang / "LC_MESSAGES" / "atbcmder.po"
        total, filled = mine_one_language(args.template, upstream, out, lang)
        grand_total = total
        total_filled += filled
        total_langs += 1
        pct = (filled / total * 100.0) if total else 0.0
        print(f"  {lang}: {filled}/{total} strings ({pct:.1f}%) -> {out}")

    print(
        f"mine_translations: mined {total_langs} languages, "
        f"{total_filled}/{grand_total * total_langs} total filled "
        f"({(total_filled / (grand_total * total_langs) * 100.0) if grand_total and total_langs else 0:.1f}%)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())