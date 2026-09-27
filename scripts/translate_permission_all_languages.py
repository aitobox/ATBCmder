#!/usr/bin/env python3
"""
Populate permission onboarding & drag-to-grant panel translations
across all 31 supported languages in ATBCmder.
"""
from __future__ import annotations

import ast
import re
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from scripts.auto_translate_po import GTRANS_LANG_MAP, translate_bulk
from scripts.compile_mo import compile_po_to_mo
from scripts.mine_translations import parse_po

LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
POT_FILE = LOCALE_DIR / "atbcmder.pot"

CYR_TO_LAT_SR = {
    'А': 'A', 'Б': 'B', 'В': 'V', 'Г': 'G', 'Д': 'D', 'Ђ': 'Đ', 'Е': 'E', 'Ж': 'Ž',
    'З': 'Z', 'И': 'I', 'Ј': 'J', 'К': 'K', 'Л': 'L', 'Љ': 'Lj', 'М': 'M', 'Н': 'N',
    'Њ': 'Nj', 'О': 'O', 'П': 'P', 'Р': 'R', 'С': 'S', 'Т': 'T', 'Ћ': 'Ć', 'У': 'U',
    'Ф': 'F', 'Х': 'H', 'Ц': 'C', 'Ч': 'Č', 'Џ': 'Dž', 'Ш': 'Š',
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ђ': 'đ', 'е': 'e', 'ж': 'ž',
    'з': 'z', 'и': 'i', 'ј': 'j', 'к': 'k', 'л': 'l', 'љ': 'lj', 'м': 'm', 'н': 'n',
    'њ': 'nj', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'ћ': 'ć', 'у': 'u',
    'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'č', 'џ': 'dž', 'ш': 'š',
}


def sr_to_latin(text: str) -> str:
    """Convert Serbian Cyrillic to Serbian Latin script."""
    digraphs = {
        'Љ': 'Lj', 'Њ': 'Nj', 'Џ': 'Dž',
        'љ': 'lj', 'њ': 'nj', 'џ': 'dž'
    }
    t = text
    for cyr, lat in digraphs.items():
        t = t.replace(cyr, lat)
    return "".join(CYR_TO_LAT_SR.get(c, c) for c in t)


def mask_tokens(text: str) -> str:
    """Mask placeholders and newlines so machine translation keeps them intact."""
    t = re.sub(r"%([0-9]+)", r"__PHNUM_\1__", text)
    t = re.sub(r"%([sdfne])", r"__PHSTR_\1__", t)
    t = t.replace("\n", " __PH_NL__ ")
    return t


def unmask_tokens(text: str) -> str:
    """Restore placeholders and newlines."""
    t = text
    t = re.sub(r"__\s*(?:PHNUM|ПХНУМ|phnum|пхнум)_([0-9]+)\s*__", r"%\1", t)
    t = re.sub(
        r"__\s*(?:PHSTR|ПХСТР|phstr|пхстр)_([sdfneс])\s*__",
        lambda m: "%s" if m.group(1) == "\u0441" else f"%{m.group(1)}",
        t,
    )
    t = re.sub(r"\s*__\s*(?:PH_NL|ПХ_НЛ|ph_nl|пх_нл|PH\s*NL|ПХ\s*НЛ)\s*__\s*", "\n", t)
    return t.strip()


def validate_tokens(orig: str, trans: str) -> bool:
    """Ensure all placeholders (%s, %d, etc.) in orig appear in trans."""
    orig_strs = sorted(re.findall(r"%[sdfne]", orig))
    trans_strs = sorted(re.findall(r"%[sdfne]", trans))
    return orig_strs == trans_strs


def format_entry(msgid: str, msgstr: str) -> str:
    def format_val(prefix: str, val: str) -> str:
        if "\n" in val:
            lines = val.split("\n")
            parts = [f'{prefix} ""']
            for idx, line in enumerate(lines):
                suffix = "\\n" if idx < len(lines) - 1 else ""
                escaped = line.replace("\\", "\\\\").replace('"', '\\"')
                parts.append(f'"{escaped}{suffix}"')
            return "\n".join(parts)
        else:
            escaped = val.replace("\\", "\\\\").replace('"', '\\"')
            return f'{prefix} "{escaped}"'

    return f"{format_val('msgid', msgid)}\n{format_val('msgstr', msgstr)}\n\n"


def extract_tr_strings(filename: Path) -> list[str]:
    with open(filename, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
    res: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "tr":
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    res.append(node.args[0].value)
    return res


def main() -> int:
    source_files = [
        REPO_ROOT / "src" / "atbcmder" / "ui" / "permission_onboarding.py",
        REPO_ROOT / "src" / "atbcmder" / "platform" / "macos_native_drag_panel.py",
    ]

    all_keys = []
    for sf in source_files:
        all_keys.extend(extract_tr_strings(sf))
    unique_keys = list(dict.fromkeys(all_keys))
    print(f"Found {len(unique_keys)} permission strings to audit across locales.")

    all_locales = sorted([
        d.name for d in LOCALE_DIR.iterdir()
        if d.is_dir() and d.name != "__pycache__"
    ])

    for locale in all_locales:
        if locale in ("zh_CN", "zh_TW"):
            print(f"[{locale}] Native human translations already in place, skipping.")
            continue

        po_path = LOCALE_DIR / locale / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            continue

        entries = parse_po(po_path)
        missing_keys = [k for k in unique_keys if k not in entries or not entries[k].msgstr]
        if not missing_keys:
            print(f"[{locale}] All {len(unique_keys)} keys already translated.")
            continue

        print(f"[{locale}] Translating {len(missing_keys)} missing strings...")

        # For sr@latin, translate to sr then transliterate
        gt_lang = "sr" if locale == "sr@latin" else GTRANS_LANG_MAP.get(locale)
        if not gt_lang:
            print(f"[{locale}] No translator mapped for {locale}, skipping.")
            continue

        # Batch translate with token masking
        translations: dict[str, str] = {}
        batch_size = 15
        for i in range(0, len(missing_keys), batch_size):
            batch = missing_keys[i : i + batch_size]
            masked_batch = [mask_tokens(s) for s in batch]
            raw_trans = translate_bulk(masked_batch, gt_lang)
            time.sleep(0.4)

            for orig, raw_t in zip(batch, raw_trans):
                if not raw_t:
                    translations[orig] = orig
                    continue
                unmasked = unmask_tokens(raw_t)
                if locale == "sr@latin":
                    unmasked = sr_to_latin(unmasked)

                if validate_tokens(orig, unmasked):
                    translations[orig] = unmasked
                else:
                    print(f"[{locale}] Warning: token validation failed for {orig!r} -> {unmasked!r}, falling back.")
                    translations[orig] = orig

        # Append missing translations to po_path
        to_append = []
        for k in missing_keys:
            if k in translations:
                to_append.append((k, translations[k]))

        if to_append:
            with open(po_path, "a", encoding="utf-8") as f:
                for msgid, val in to_append:
                    f.write(format_entry(msgid, val))
            print(f"[{locale}] Appended {len(to_append)} translations to {po_path.name}")

    print("\n=== Recompiling all .mo catalogs ===")
    from scripts.compile_mo import main as compile_main
    compile_main(["--locale-dir", str(LOCALE_DIR)])
    print("Completed successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
