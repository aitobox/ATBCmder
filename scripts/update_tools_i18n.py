#!/usr/bin/env python3
"""Update &Tools menu translation across all 30 locales and recompile .mo files."""
from __future__ import annotations

import re
from pathlib import Path
from scripts.compile_mo import compile_po_to_mo

TOOLS_MENU_TRANSLATIONS: dict[str, str] = {
    "be": "&Інструменты",
    "bg": "&Инструменти",
    "ca": "&Eines",
    "cs": "&Nástroje",
    "da": "&Værktøjer",
    "de": "&Tools",
    "el": "&Εργαλεία",
    "es": "&Herramientas",
    "fr": "&Outils",
    "hr": "&Alatke",
    "hu": "&Eszközök",
    "it": "&Strumenti",
    "ja": "ツール(&T)",
    "ko": "도구(&T)",
    "nb": "&Verktøy",
    "nl": "&Gereedschappen",
    "nn": "&Verktøy",
    "pl": "&Narzędzia",
    "pt": "&Ferramentas",
    "pt_BR": "&Ferramentas",
    "ro": "Unelte (&t)",
    "ru": "&Инструменты",
    "sk": "&Nástroje",
    "sl": "&Orodja",
    "sr": "&Алатке",
    "sr@latin": "&Alatke",
    "tr": "&Araçlar",
    "uk": "&Інструменти",
    "zh_CN": "工具(&T)",
    "zh_TW": "工具(&T)",
}

def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    pattern_undo = re.compile(r"(\n(?:#:.*\n)*msgid \"&Undo\")")

    for lang, trans in sorted(TOOLS_MENU_TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"Skipping {lang}: {po_path} does not exist")
            continue

        content = po_path.read_text(encoding="utf-8")
        entry_block = f'#: src/atbcmder/ui/main_window.py:1971\nmsgid "&Tools"\nmsgstr "{trans}"\n\n'

        if 'msgid "&Tools"' in content:
            # Replace existing entry
            content = re.sub(
                r'msgid "&Tools"\nmsgstr ".*?"',
                f'msgid "&Tools"\nmsgstr "{trans}"',
                content
            )
        else:
            # Insert before &Undo block
            m = pattern_undo.search(content)
            if m:
                content = content[:m.start(1)] + "\n" + entry_block + content[m.start(1):].lstrip("\n")
            else:
                content = content + "\n" + entry_block

        po_path.write_text(content, encoding="utf-8")
        mo_path = po_path.with_suffix(".mo")
        n = compile_po_to_mo(po_path, mo_path)
        print(f"[{lang:8}] Updated &Tools -> {trans:15} | compiled {n} entries to .mo")

if __name__ == "__main__":
    main()
