#!/usr/bin/env python3
"""Update Directory History tooltip translation across all 31 locales and recompile .mo files."""
from __future__ import annotations

import re
from pathlib import Path
from scripts.compile_mo import compile_po_to_mo

HISTORY_TOOLTIP_TRANSLATIONS: dict[str, str] = {
    "ar": r"تاريخ الدليل.\n\nالاختصار: Alt+Down\nللخلف: Alt+Left\nللأمام: Alt+Right",
    "be": r"Гісторыя каталога.\n\nСпалучэнне клавіш: Alt+Down\nНазад: Alt+Left\nУперад: Alt+Right",
    "bg": r"История на директорията.\n\nПряк път: Alt+Down\nНазад: Alt+Left\nНапред: Alt+Right",
    "ca": r"Historial de directoris.\n\nDrecera: Alt+Down\nEnrere: Alt+Left\nEndavant: Alt+Right",
    "cs": r"Historie adresářů.\n\nZkratka: Alt+Down\nZpět: Alt+Left\nVpřed: Alt+Right",
    "da": r"Mappehistorik.\n\nGenvej: Alt+Down\nTilbage: Alt+Left\nFrem: Alt+Right",
    "de": r"Ordner-Historie.\n\nTastenkürzel: Alt+Down\nZurück: Alt+Left\nVor: Alt+Right",
    "el": r"Ιστορικό καταλόγου.\n\nΣυντόμευση: Alt+Down\nΠίσω: Alt+Left\nΕμπρός: Alt+Right",
    "es": r"Historial del directorio.\n\nAtajo: Alt+Down\nAtrás: Alt+Left\nAdelante: Alt+Right",
    "fr": r"Historique des dossiers.\n\nRaccourci : Alt+Down\nPrécédent : Alt+Left\nSuivant : Alt+Right",
    "hr": r"Povijest imenika.\n\nPrečac: Alt+Down\nNatrag: Alt+Left\nNaprijed: Alt+Right",
    "hu": r"Címtártörténet.\n\nGyorsbillentyű: Alt+Down\nVissza: Alt+Left\nElőre: Alt+Right",
    "it": r"Cronologia delle directory.\n\nScorciatoia: Alt+Down\nIndietro: Alt+Left\nAvanti: Alt+Right",
    "ja": r"ディレクトリ履歴。\n\nショートカット: Alt+Down\n戻る: Alt+Left\n進む: Alt+Right",
    "ko": r"디렉토리 기록.\n\n단축키: Alt+Down\n뒤로: Alt+Left\n앞으로: Alt+Right",
    "nb": r"Kataloghistorikk.\n\nSnarvei: Alt+Down\nTilbake: Alt+Left\nFram: Alt+Right",
    "nl": r"Directorygeschiedenis.\n\nSneltoets: Alt+Down\nTerug: Alt+Left\nVooruit: Alt+Right",
    "nn": r"Kataloghistorikk.\n\nSnarvei: Alt+Down\nTilbake: Alt+Left\nFram: Alt+Right",
    "pl": r"Historia katalogu.\n\nSkrót: Alt+Down\nWstecz: Alt+Left\nDalej: Alt+Right",
    "pt": r"Histórico do diretório.\n\nAtalho: Alt+Down\nRecuar: Alt+Left\nAvançar: Alt+Right",
    "pt_BR": r"Histórico do diretório.\n\nAtalho: Alt+Down\nVoltar: Alt+Left\nAvançar: Alt+Right",
    "ro": r"Istoric foldere.\n\nComandă rapidă: Alt+Down\nÎnapoi: Alt+Left\nÎnainte: Alt+Right",
    "ru": r"История каталогов.\n\nСочетание клавиш: Alt+Down\nНазад: Alt+Left\nВперед: Alt+Right",
    "sk": r"História adresárov.\n\nSkratka: Alt+Down\nDozadu: Alt+Left\nDopredu: Alt+Right",
    "sl": r"Zgodovina imenika.\n\nBližnjica: Alt+Down\nNazaj: Alt+Left\nNaprej: Alt+Right",
    "sr": r"Историја именика.\n\nПречица: Alt+Down\nНазад: Alt+Left\nНапред: Alt+Right",
    "sr@latin": r"Istorija imenika.\n\nPrečica: Alt+Down\nNazad: Alt+Left\nNapred: Alt+Right",
    "tr": r"Dizin Geçmişi.\n\nKısayol: Alt+Down\nGeri: Alt+Left\nİleri: Alt+Right",
    "uk": r"Історія каталогів.\n\nСполучення клавіш: Alt+Down\nНазад: Alt+Left\nВперед: Alt+Right",
    "zh_CN": r"目录历史记录。\n\n快捷键: Alt+Down\n后退: Alt+Left\n前进: Alt+Right",
    "zh_TW": r"目錄歷史記錄。\n\n快捷鍵: Alt+Down\n後退: Alt+Left\n前進: Alt+Right",
}

NEW_MSGID_LITERAL = r"Directory History.\n\nShortcut: Alt+Down\nBack: Alt+Left\nForward: Alt+Right"

PO_PATTERN = re.compile(r'msgid "Directory History\.\\n\\nShortcut: Alt\+Down"\nmsgstr ".*?"')
POT_PATTERN = re.compile(r'msgid ""\n"Directory History\.\\n"\n"\\n"\n"Shortcut: Alt\+Down"\nmsgstr ""')

def update_pot(pot_path: Path) -> None:
    content = pot_path.read_text(encoding="utf-8")
    new_entry = f'msgid "{NEW_MSGID_LITERAL}"\nmsgstr ""'
    new_content, count = POT_PATTERN.subn(lambda m: new_entry, content, count=1)
    pot_path.write_text(new_content, encoding="utf-8")
    print(f"Updated POT file: replaced {count} occurrence(s)")

def update_po_files() -> None:
    locale_dir = Path("src/atbcmder/locale")
    update_pot(locale_dir / "atbcmder.pot")

    for lang, trans in sorted(HISTORY_TOOLTIP_TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"Skipping {lang}: {po_path} does not exist")
            continue

        content = po_path.read_text(encoding="utf-8")
        new_entry = f'msgid "{NEW_MSGID_LITERAL}"\nmsgstr "{trans}"'

        new_content, count = PO_PATTERN.subn(lambda m: new_entry, content, count=1)
        if count == 0:
            print(f"[{lang:8}] ERROR: exact regex did not match")
            continue

        po_path.write_text(new_content, encoding="utf-8")
        mo_path = po_path.with_suffix(".mo")
        n = compile_po_to_mo(po_path, mo_path)
        print(f"[{lang:8}] Updated -> compiled {n} entries to .mo")

if __name__ == "__main__":
    update_po_files()
