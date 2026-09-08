#!/usr/bin/env python3
"""
Populate translations for External App Fallback and File Associations
across all 30 supported languages in ATBCmder.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from time import sleep

from scripts.auto_translate_po import GTRANS_LANG_MAP, translate_bulk
from scripts.mine_translations import parse_po, render_po, PoEntry
from scripts.add_external_app_translations import NEW_ENTRIES_ZH_CN

REPO_ROOT = Path(__file__).parent.parent
LOCALE_DIR = REPO_ROOT / "src" / "atbcmder" / "locale"
KEYS_TO_TRANSLATE = list(NEW_ENTRIES_ZH_CN.keys())


def validate_placeholders(orig: str, trans: str) -> bool:
    """Ensure all %s, %f, %d, %n, %e in orig appear in trans."""
    tokens = re.findall(r"%[sdfne]", orig)
    trans_tokens = re.findall(r"%[sdfne]", trans)
    return sorted(tokens) == sorted(trans_tokens)


def translate_for_lang(lang: str, missing_keys: list[str]) -> dict[str, str]:
    gt_lang = GTRANS_LANG_MAP.get(lang)
    if not gt_lang:
        print(f"No Google Translate mapping for {lang}, skipping.")
        return {}

    # Translate in batches of 20
    batch_size = 20
    results: dict[str, str] = {}

    for i in range(0, len(missing_keys), batch_size):
        batch = missing_keys[i : i + batch_size]
        translated = translate_bulk(batch, gt_lang)
        sleep(0.5)

        for orig, trans in zip(batch, translated):
            clean_trans = trans.strip() if trans else ""
            # If placeholders match, use it
            if clean_trans and validate_placeholders(orig, clean_trans):
                results[orig] = clean_trans
            else:
                # If translation dropped a placeholder, attempt safe fix or fallback
                if clean_trans and "%s" in orig and clean_trans.count("%s") != orig.count("%s"):
                    # Missing %s, fallback to original to avoid crash
                    print(f"Warning [{lang}]: placeholder mismatch for '{orig}' -> '{clean_trans}', using orig")
                    results[orig] = orig
                elif clean_trans:
                    results[orig] = clean_trans
                else:
                    results[orig] = orig

    return results


def main() -> int:
    print(f"Checking 30 languages for {len(KEYS_TO_TRANSLATE)} target keys...")

    all_locales = sorted([
        d.name for d in LOCALE_DIR.iterdir()
        if d.is_dir() and d.name != "__pycache__"
    ])

    for locale in all_locales:
        po_path = LOCALE_DIR / locale / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            continue

        entries = parse_po(po_path)

        # Find which keys are missing or empty
        missing = [
            k for k in KEYS_TO_TRANSLATE
            if k not in entries or not entries[k].msgstr
        ]

        if not missing:
            print(f"[{locale}] All keys translated.")
            continue

        print(f"[{locale}] Translating {len(missing)} missing keys...")
        translations = translate_for_lang(locale, missing)

        for k, trans_str in translations.items():
            if k in entries:
                entries[k].msgstr = trans_str
            else:
                entries[k] = PoEntry(msgid=k, msgstr=trans_str)

        entry_list = list(entries.values())
        po_path.write_text(render_po(entry_list, language=locale), encoding="utf-8")
        print(f"[{locale}] Saved {len(translations)} translations.")

    print("\nAll languages updated successfully!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
