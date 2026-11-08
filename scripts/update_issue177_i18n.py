#!/usr/bin/env python3
"""Add issue #177 "open new tabs next to the current tab" string to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/options/page_tabs.py"
MSGID = "Open new tabs next to the current tab"

TRANSLATIONS: dict[str, str] = {
    "ar": "فتح علامات التبويب الجديدة بجوار علامة التبويب الحالية",
    "be": "Адкрываць новыя ўкладкі побач з бягучай",
    "bg": "Отваряне на новите раздели до текущия",
    "ca": "Obre les pestanyes noves al costat de l'actual",
    "cs": "Otevírat nové karty vedle aktuální karty",
    "da": "Åbn nye faneblade ved siden af det aktuelle",
    "de": "Neue Tabs neben dem aktuellen Tab öffnen",
    "el": "Άνοιγμα νέων καρτελών δίπλα στην τρέχουσα",
    "es": "Abrir las pestañas nuevas junto a la actual",
    "fr": "Ouvrir les nouveaux onglets à côté de l'onglet actuel",
    "hr": "Otvaraj nove kartice pokraj trenutne",
    "hu": "Új lapok megnyitása az aktuális lap mellett",
    "it": "Apri le nuove schede accanto a quella corrente",
    "ja": "新しいタブを現在のタブの隣に開く",
    "ko": "새 탭을 현재 탭 바로 옆에 열기",
    "nb": "Åpne nye faner ved siden av gjeldende fane",
    "nl": "Nieuwe tabbladen naast het huidige tabblad openen",
    "nn": "Opna nye faner ved sida av gjeldande fane",
    "pl": "Otwieraj nowe karty obok bieżącej",
    "pt": "Abrir novos separadores junto ao atual",
    "pt_BR": "Abrir novas abas ao lado da aba atual",
    "ro": "Deschide filele noi lângă fila curentă",
    "ru": "Открывать новые вкладки рядом с текущей",
    "sk": "Otvárať nové karty vedľa aktuálnej karty",
    "sl": "Odpri nove zavihke ob trenutnem zavihku",
    "sr": "Отварај нове картице поред тренутне",
    "sr@latin": "Otvaraj nove kartice pored trenutne",
    "tr": "Yeni sekmeleri geçerli sekmenin yanında aç",
    "uk": "Відкривати нові вкладки поруч із поточною",
    "zh_CN": "在当前标签旁打开新标签",
    "zh_TW": "在目前分頁旁開啟新分頁",
}


def main() -> None:
    base.REF = REF
    locale_dir = Path("src/atbcmder/locale")
    print(f"[pot     ] added {base._upsert(locale_dir / 'atbcmder.pot', [(MSGID, '')])}")
    for lang, msgstr in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = base._upsert(po_path, [(MSGID, msgstr)])
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
