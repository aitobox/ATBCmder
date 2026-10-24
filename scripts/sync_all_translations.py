#!/usr/bin/env python3
"""
Synchronize and polish translations across all supported languages in ATBCmder.

Key Features:
1. Accurate technical terminology & idiomatic humanized polish (via CURATED_TRANSLATIONS).
2. Integration with offline dictionary repositories (de, fr, ja, ko, es, it, ru, pt, etc.).
3. Automated batch translation for remaining untranslated strings with rate limiting.
4. Strict placeholder validation (%s, %d, etc.) to prevent runtime crashes.
5. Dynamic accelerator (&) and punctuation normalization.
6. Automatic compile to binary .mo catalogs.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from time import sleep
from typing import Dict, List, Optional, Set

# Ensure repo root is on sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.auto_translate_po import GTRANS_LANG_MAP, translate_bulk
from scripts.compile_mo import compile_po_to_mo
from scripts.glossary_data import CURATED_TRANSLATIONS
from scripts.mine_translations import PoEntry, parse_po, render_po

# Try importing pre-existing offline dictionaries if available
OFFLINE_DICTS: dict[str, dict[str, str]] = {}
try:
    from scripts.translations_de_fr import DE, FR
    OFFLINE_DICTS["de"] = DE
    OFFLINE_DICTS["fr"] = FR
except ImportError:
    pass

try:
    from scripts.translations_ja_ko import JA, KO
    OFFLINE_DICTS["ja"] = JA
    OFFLINE_DICTS["ko"] = KO
except ImportError:
    pass

try:
    from scripts.translations_es_it import ES, IT
    OFFLINE_DICTS["es"] = ES
    OFFLINE_DICTS["it"] = IT
except ImportError:
    pass

try:
    from scripts.translations_ru_pt import PT, RU
    OFFLINE_DICTS["ru"] = RU
    OFFLINE_DICTS["pt"] = PT
    OFFLINE_DICTS["pt_BR"] = PT
except ImportError:
    pass


def extract_placeholders(s: str) -> list[str]:
    """Find all standard format specifiers like %s, %d, %.1f, %1$s, etc."""
    return re.findall(r"%[0-9]*\.?[0-9]*[sdfneg]|%\d+\$[sdfneg]|%[sdfneg]", s)


def validate_and_fix_placeholders(orig: str, trans: str) -> tuple[bool, str]:
    """Ensure all placeholders in orig are preserved in trans.

    Returns (is_valid, fixed_trans). If placeholders cannot be reconciled,
    returns (False, orig) to guarantee safe fallback.
    """
    orig_ph = extract_placeholders(orig)
    if not orig_ph:
        return True, trans

    # Clean up accidental spaces introduced by translation APIs like '% s' -> '%s'
    cleaned_trans = re.sub(r"%\s+([0-9]*\.?[0-9]*[sdfneg])", r"%\1", trans)
    trans_ph = extract_placeholders(cleaned_trans)

    if sorted(orig_ph) == sorted(trans_ph):
        return True, cleaned_trans

    # If count is same but case differed (e.g. %S instead of %s)
    cleaned_case = re.sub(r"%S\b", "%s", cleaned_trans)
    cleaned_case = re.sub(r"%D\b", "%d", cleaned_case)
    if sorted(orig_ph) == sorted(extract_placeholders(cleaned_case)):
        return True, cleaned_case

    # Validation failed: translation dropped or corrupted placeholders!
    return False, orig


def post_process_translation(orig: str, trans: str, lang: str) -> str:
    """Normalize keyboard accelerators (&), punctuation, and whitespace."""
    if not trans:
        return ""

    result = trans.strip()

    # 1. Punctuation alignment: trailing colon
    if orig.rstrip().endswith(":") and not (result.endswith(":") or result.endswith("：")):
        result = result.rstrip() + ":"
    elif orig.rstrip().endswith("...") and not (result.endswith("...") or result.endswith("…")):
        result = result.rstrip() + "..."
    elif orig.rstrip().endswith("…") and not (result.endswith("...") or result.endswith("…")):
        result = result.rstrip() + "…"

    # 2. Accelerator key '&' handling
    # E.g. '&About' -> JA: 'エディターについて(&A)' or DE: '&Über'
    amp_match = re.search(r"&([a-zA-Z0-9])", orig)
    if amp_match and "&" not in result:
        shortcut = amp_match.group(1)
        if lang in ("ja", "ko", "zh_CN", "zh_TW"):
            # CJK standard pattern: 機能名(&X)
            result = f"{result}(&{shortcut.upper()})"
        else:
            # European languages: insert before matching letter if present
            idx = result.lower().find(shortcut.lower())
            if idx >= 0:
                result = result[:idx] + "&" + result[idx:]
            else:
                result = "&" + result

    # 3. Preserve leading / trailing newlines and spaces
    if orig.startswith("\n") and not result.startswith("\n"):
        result = "\n" + result
    if orig.endswith("\n") and not result.endswith("\n"):
        result = result + "\n"

    return result


def sync_locale(
    locale: str,
    pot_entries: dict[str, PoEntry],
    locale_dir: Path,
    dry_run: bool = False,
    force_curated: bool = True,
) -> int:
    """Sync a single locale against POT entries.

    Returns the number of translated entries added or updated.
    """
    po_path = locale_dir / locale / "LC_MESSAGES" / "atbcmder.po"
    mo_path = locale_dir / locale / "LC_MESSAGES" / "atbcmder.mo"

    if not po_path.exists():
        print(f"[{locale}] Skipping (PO file not found at {po_path})")
        return 0

    po_entries = parse_po(po_path)
    curated = CURATED_TRANSLATIONS.get(locale, {})
    offline = OFFLINE_DICTS.get(locale, {})

    updated_count = 0
    missing_keys: list[str] = []

    # 1. Apply curated translations (humanized / polished terms)
    for key in pot_entries:
        if not key:
            continue

        existing_entry = po_entries.get(key)
        existing_val = existing_entry.msgstr if existing_entry else ""

        if key in curated and (force_curated or not existing_val):
            polished = curated[key]
            if existing_val != polished:
                if existing_entry:
                    existing_entry.msgstr = polished
                else:
                    po_entries[key] = PoEntry(msgid=key, msgstr=polished)
                updated_count += 1
                continue

    # Also ensure any curated keys present in po_entries (even if not in current POT) are updated
    for key, polished in curated.items():
        if key in po_entries and po_entries[key].msgstr != polished and force_curated:
            po_entries[key].msgstr = polished
            updated_count += 1

        # If still missing or empty
        if key not in po_entries or not po_entries[key].msgstr:
            # 2. Check offline dictionary
            if key in offline and offline[key]:
                val = offline[key]
                is_valid, fixed_val = validate_and_fix_placeholders(key, val)
                if is_valid:
                    if key in po_entries:
                        po_entries[key].msgstr = fixed_val
                    else:
                        po_entries[key] = PoEntry(msgid=key, msgstr=fixed_val)
                    updated_count += 1
                    continue

            # Need online translation
            missing_keys.append(key)

    # 3. Batch translate remaining missing keys
    gt_lang = GTRANS_LANG_MAP.get(locale)
    if missing_keys and gt_lang:
        print(f"[{locale}] Translating {len(missing_keys)} missing keys via bulk API...")
        batch_size = 25
        for i in range(0, len(missing_keys), batch_size):
            chunk = missing_keys[i : i + batch_size]
            translated_chunk = translate_bulk(chunk, gt_lang)
            sleep(0.8)  # Rate-limiting safety pause

            for orig_key, raw_trans in zip(chunk, translated_chunk):
                if not raw_trans:
                    continue
                processed = post_process_translation(orig_key, raw_trans, locale)
                is_valid, safe_trans = validate_and_fix_placeholders(orig_key, processed)
                if not is_valid:
                    print(f"  Warning [{locale}]: placeholder mismatch for '{orig_key}', keeping original")
                    safe_trans = orig_key

                if orig_key in po_entries:
                    po_entries[orig_key].msgstr = safe_trans
                else:
                    po_entries[orig_key] = PoEntry(msgid=orig_key, msgstr=safe_trans)
                updated_count += 1

    print(f"[{locale}] Total updated/filled: {updated_count} entries.")

    if updated_count > 0 and not dry_run:
        # Write back PO
        entry_list = []
        if "" in po_entries:
            entry_list.append(po_entries.pop(""))
        for k in sorted(po_entries.keys()):
            entry_list.append(po_entries[k])

        po_text = render_po(entry_list, language=locale)
        po_path.write_text(po_text, encoding="utf-8")

        # Compile MO
        compiled_count = compile_po_to_mo(po_path, mo_path)
        print(f"[{locale}] Successfully saved PO and compiled MO ({compiled_count} entries).")

    return updated_count


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync and polish i18n translations across all languages.")
    parser.add_argument("--lang", nargs="*", help="Specific language code(s) to sync (e.g. ja de fr). Default: all.")
    parser.add_argument("--dry-run", action="store_true", help="Analyze without saving changes.")
    parser.add_argument("--no-force-curated", action="store_true", help="Do not override existing msgstr with curated glossary.")
    args = parser.parse_args()

    locale_dir = REPO_ROOT / "src" / "atbcmder" / "locale"
    pot_path = locale_dir / "atbcmder.pot"

    if not pot_path.exists():
        print(f"Error: POT template not found at {pot_path}", file=sys.stderr)
        return 1

    print(f"Reading template: {pot_path}")
    pot_entries = parse_po(pot_path)
    print(f"Template contains {len(pot_entries)} keys.")

    all_locales = sorted([
        d.name for d in locale_dir.iterdir()
        if d.is_dir() and d.name != "__pycache__" and (d / "LC_MESSAGES" / "atbcmder.po").exists()
    ])

    target_locales = args.lang if args.lang else all_locales
    print(f"Target locales ({len(target_locales)}): {', '.join(target_locales)}")

    total_updated = 0
    for loc in target_locales:
        if loc not in all_locales:
            print(f"Warning: locale '{loc}' not found in {locale_dir}, skipping.")
            continue
        try:
            total_updated += sync_locale(
                locale=loc,
                pot_entries=pot_entries,
                locale_dir=locale_dir,
                dry_run=args.dry_run,
                force_curated=not args.no_force_curated,
            )
        except Exception as e:
            print(f"Error syncing locale [{loc}]: {e}", file=sys.stderr)

    print(f"\nAll done! Total updated translations: {total_updated}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
