#!/usr/bin/env python3
"""Add issue #118 unsafe remote name message to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "Skipped unsafe remote name: %s",
]

TRANSLATIONS: dict[str, tuple[str]] = {
    'ar': ('تم تخطي اسم بعيد غير آمن: %s',),
    'be': ('Прапушчана небяспечная аддаленая назва: %s',),
    'bg': ('Пропуснато опасно отдалечено име: %s',),
    'ca': ("S'ha omès un nom remot no segur: %s",),
    'cs': ('Přeskočen nebezpečný vzdálený název: %s',),
    'da': ('Usikkert fjernnavn sprunget over: %s',),
    'de': ('Unsicherer entfernter Name übersprungen: %s',),
    'el': ('Παραλείφθηκε μη ασφαλές απομακρυσμένο όνομα: %s',),
    'es': ('Se omitió un nombre remoto no seguro: %s',),
    'fr': ('Nom distant dangereux ignoré : %s',),
    'hr': ('Preskočen nesiguran udaljeni naziv: %s',),
    'hu': ('Nem biztonságos távoli név kihagyva: %s',),
    'it': ('Ignorato nome remoto non sicuro: %s',),
    'ja': ('安全でないリモート名をスキップしました: %s',),
    'ko': ('안전하지 않은 원격 이름을 건너뛰었습니다: %s',),
    'nb': ('Hoppet over usikkert eksternt navn: %s',),
    'nl': ('Onveilige externe naam overgeslagen: %s',),
    'nn': ('Hoppa over usikkert eksternt namn: %s',),
    'pl': ('Pominięto niebezpieczną nazwę zdalną: %s',),
    'pt': ('Nome remoto inseguro ignorado: %s',),
    'pt_BR': ('Nome remoto inseguro ignorado: %s',),
    'ro': ('S-a omis un nume la distanță nesigur: %s',),
    'ru': ('Пропущено небезопасное удалённое имя: %s',),
    'sk': ('Preskočený nebezpečný vzdialený názov: %s',),
    'sl': ('Preskočeno nevarno oddaljeno ime: %s',),
    'sr': ('Прескочено небезбедно удаљено име: %s',),
    'sr@latin': ('Preskočeno nebezbedno udaljeno ime: %s',),
    'tr': ('Güvenli olmayan uzak ad atlandı: %s',),
    'uk': ('Пропущено небезпечну віддалену назву: %s',),
    'zh_CN': ('已跳过不安全的远程文件名：%s',),
    'zh_TW': ('已略過不安全的遠端檔名：%s',),
}

REF = "#: src/atbcmder/vfs/network_transfer.py"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _append_missing(path: Path, pairs: list[tuple[str, str]]) -> int:
    content = path.read_text(encoding="utf-8")
    added = 0
    for msgid, msgstr in pairs:
        if f'msgid "{_esc(msgid)}"' in content:
            continue
        content = content.rstrip("\n") + f'\n\n{REF}\nmsgid "{_esc(msgid)}"\nmsgstr "{_esc(msgstr)}"\n'
        added += 1
    path.write_text(content, encoding="utf-8")
    return added


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    print(f"[pot     ] added {_append_missing(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _append_missing(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] added {n}, compiled {count}")


if __name__ == "__main__":
    main()
