#!/usr/bin/env python3
"""Add issue #157 stream-copy safety strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/core/stream_copy_worker.py"

IDS = [
    'Cannot copy folder "%s" into itself.',
    "%d file(s) could not be copied.",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["لا يمكن نسخ المجلد \"%s\" إلى داخل نفسه.", "تعذّر نسخ %d ملف (ملفات)."],
    "be": ["Немагчыма скапіяваць тэчку «%s» у саму сябе.", "Не ўдалося скапіяваць файлаў: %d."],
    "bg": ["Папката „%s“ не може да бъде копирана в самата себе си.", "Неуспешно копиране на %d файл(а)."],
    "ca": ["No es pot copiar la carpeta «%s» dins d'ella mateixa.", "No s'han pogut copiar %d fitxer(s)."],
    "cs": ["Složku „%s“ nelze kopírovat do sebe sama.", "Nepodařilo se zkopírovat souborů: %d."],
    "da": ["Mappen \"%s\" kan ikke kopieres ind i sig selv.", "%d fil(er) kunne ikke kopieres."],
    "de": ["Der Ordner „%s“ kann nicht in sich selbst kopiert werden.", "%d Datei(en) konnte(n) nicht kopiert werden."],
    "el": ["Δεν είναι δυνατή η αντιγραφή του φακέλου «%s» μέσα στον εαυτό του.", "Δεν ήταν δυνατή η αντιγραφή %d αρχείου(ων)."],
    "es": ["No se puede copiar la carpeta «%s» dentro de sí misma.", "No se pudieron copiar %d archivo(s)."],
    "fr": ["Impossible de copier le dossier « %s » dans lui-même.", "%d fichier(s) n'ont pas pu être copiés."],
    "hr": ["Mapa „%s” ne može se kopirati u samu sebe.", "Nije moguće kopirati datoteka: %d."],
    "hu": ["A(z) „%s” mappa nem másolható önmagába.", "%d fájlt nem sikerült átmásolni."],
    "it": ["Impossibile copiare la cartella «%s» al suo interno.", "Impossibile copiare %d file."],
    "ja": ["フォルダー「%s」をそれ自身の中へコピーすることはできません。", "%d 個のファイルをコピーできませんでした。"],
    "ko": ["폴더 \"%s\"을(를) 자기 자신 안으로 복사할 수 없습니다.", "파일 %d개를 복사하지 못했습니다."],
    "nb": ["Mappen «%s» kan ikke kopieres inn i seg selv.", "%d fil(er) kunne ikke kopieres."],
    "nl": ["De map ‘%s’ kan niet naar zichzelf worden gekopieerd.", "%d bestand(en) kon(den) niet worden gekopieerd."],
    "nn": ["Mappa «%s» kan ikkje kopierast inn i seg sjølv.", "%d fil(er) kunne ikkje kopierast."],
    "pl": ["Nie można skopiować folderu „%s” do niego samego.", "Nie udało się skopiować plików: %d."],
    "pt": ["Não é possível copiar a pasta \"%s\" para dentro de si própria.", "Não foi possível copiar %d ficheiro(s)."],
    "pt_BR": ["Não é possível copiar a pasta \"%s\" para dentro dela mesma.", "Não foi possível copiar %d arquivo(s)."],
    "ro": ["Dosarul „%s” nu poate fi copiat în el însuși.", "%d fișier(e) nu au putut fi copiate."],
    "ru": ["Невозможно скопировать папку «%s» в саму себя.", "Не удалось скопировать файлов: %d."],
    "sk": ["Priečinok „%s“ nemožno kopírovať do seba samého.", "Nepodarilo sa skopírovať súborov: %d."],
    "sl": ["Mape »%s« ni mogoče kopirati same vase.", "Datotek ni bilo mogoče kopirati: %d."],
    "sr": ["Фасцикла „%s” не може да се копира сама у себе.", "Није могуће копирати датотека: %d."],
    "sr@latin": ["Fascikla „%s” ne može da se kopira sama u sebe.", "Nije moguće kopirati datoteka: %d."],
    "tr": ["\"%s\" klasörü kendi içine kopyalanamaz.", "%d dosya kopyalanamadı."],
    "uk": ["Неможливо скопіювати теку «%s» саму в себе.", "Не вдалося скопіювати файлів: %d."],
    "zh_CN": ["无法将文件夹“%s”复制到其自身内部。", "有 %d 个文件未能复制。"],
    "zh_TW": ["無法將資料夾「%s」複製到其自身內部。", "有 %d 個檔案無法複製。"],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
    print(f"[pot     ] added {base._upsert(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = base._upsert(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
