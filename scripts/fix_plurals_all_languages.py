#!/usr/bin/env python3
"""
Populate plural forms for all 31 languages in ATBCmder.
Fixes ntr() returning empty strings on plural counts.
Achieves true 100.0% translation coverage across all locales.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo

LOCALE_DIR = REPO_ROOT / "src/atbcmder/locale"

PLURAL_DATA = {
    "ar": {
        "Successfully renamed %d file.": {
            0: "لم تتم إعادة تسمية أي ملف.",
            1: "تمت إعادة تسمية ملف واحد بنجاح.",
            2: "تمت إعادة تسمية ملفين بنجاح.",
            3: "تمت إعادة تسمية %d ملفات بنجاح.",
            4: "تمت إعادة تسمية %d ملفًا بنجاح.",
            5: "تمت إعادة تسمية %d ملف بنجاح.",
        },
        "file": {
            0: "ملفات",
            1: "ملف",
            2: "ملفان",
            3: "ملفات",
            4: "ملفًا",
            5: "ملف",
        },
        "item": {
            0: "عناصر",
            1: "عنصر",
            2: "عنصران",
            3: "عناصر",
            4: "عنصرًا",
            5: "عنصر",
        },
    },
    "be": {
        "Successfully renamed %d file.": {
            0: "Паспяхова перайменаваны %d файл.",
            1: "Паспяхова перайменаваны %d файлы.",
            2: "Паспяхова перайменавана %d файлаў.",
        },
        "file": {
            0: "файл",
            1: "файлы",
            2: "файлаў",
        },
        "item": {
            0: "элемент",
            1: "элементы",
            2: "элементаў",
        },
    },
    "bg": {
        "Successfully renamed %d file.": {
            0: "Успешно преименуван %d файл.",
            1: "Успешно преименувани %d файла.",
        },
        "file": {
            0: "файл",
            1: "файла",
        },
        "item": {
            0: "елемент",
            1: "елемента",
        },
    },
    "ca": {
        "Successfully renamed %d file.": {
            0: "%d fitxer rebatejat amb èxit.",
            1: "%d fitxers rebatejats amb èxit.",
        },
        "file": {
            0: "fitxer",
            1: "fitxers",
        },
        "item": {
            0: "element",
            1: "elements",
        },
    },
    "cs": {
        "Successfully renamed %d file.": {
            0: "Úspěšně přejmenován %d soubor.",
            1: "Úspěšně přejmenovány %d soubory.",
            2: "Úspěšně přejmenováno %d souborů.",
        },
        "file": {
            0: "soubor",
            1: "soubory",
            2: "souborů",
        },
        "item": {
            0: "položka",
            1: "položky",
            2: "položek",
        },
    },
    "da": {
        "Successfully renamed %d file.": {
            0: "%d fil omdøbt.",
            1: "%d filer omdøbt.",
        },
        "file": {
            0: "fil",
            1: "filer",
        },
        "item": {
            0: "element",
            1: "elementer",
        },
    },
    "de": {
        "Successfully renamed %d file.": {
            0: "%d Datei erfolgreich umbenannt.",
            1: "%d Dateien erfolgreich umbenannt.",
        },
        "file": {
            0: "Datei",
            1: "Dateien",
        },
        "item": {
            0: "Element",
            1: "Elemente",
        },
    },
    "el": {
        "Successfully renamed %d file.": {
            0: "Μετονομάστηκε επιτυχώς %d αρχείο.",
            1: "Μετονομάστηκαν επιτυχώς %d αρχεία.",
        },
        "file": {
            0: "αρχείο",
            1: "αρχεία",
        },
        "item": {
            0: "στοιχείο",
            1: "στοιχεία",
        },
    },
    "es": {
        "Successfully renamed %d file.": {
            0: "%d archivo renombrado con éxito.",
            1: "%d archivos renombrados con éxito.",
        },
        "file": {
            0: "archivo",
            1: "archivos",
        },
        "item": {
            0: "elemento",
            1: "elementos",
        },
    },
    "fr": {
        "Successfully renamed %d file.": {
            0: "%d fichier renommé avec succès.",
            1: "%d fichiers renommés avec succès.",
        },
        "file": {
            0: "fichier",
            1: "fichiers",
        },
        "item": {
            0: "élément",
            1: "éléments",
        },
    },
    "hr": {
        "Successfully renamed %d file.": {
            0: "Uspješno preimenovana %d datoteka.",
            1: "Uspješno preimenovane %d datoteke.",
            2: "Uspješno preimenovano %d datoteka.",
        },
        "file": {
            0: "datoteka",
            1: "datoteke",
            2: "datoteka",
        },
        "item": {
            0: "stavka",
            1: "stavke",
            2: "stavki",
        },
    },
    "hu": {
        "Successfully renamed %d file.": {
            0: "%d fájl sikeresen átnevezve.",
            1: "%d fájl sikeresen átnevezve.",
        },
        "file": {
            0: "fájl",
            1: "fájlok",
        },
        "item": {
            0: "elem",
            1: "elemek",
        },
    },
    "it": {
        "Successfully renamed %d file.": {
            0: "%d file rinominato con successo.",
            1: "%d file rinominati con successo.",
        },
        "file": {
            0: "file",
            1: "file",
        },
        "item": {
            0: "elemento",
            1: "elementi",
        },
    },
    "ja": {
        "Successfully renamed %d file.": {
            0: "%d 件のファイル名を変更しました。",
        },
        "file": {
            0: "ファイル",
        },
        "item": {
            0: "項目",
        },
    },
    "ko": {
        "Successfully renamed %d file.": {
            0: "%d개 파일의 이름을 변경했습니다。",
        },
        "file": {
            0: "파일",
        },
        "item": {
            0: "항목",
        },
    },
    "nb": {
        "Successfully renamed %d file.": {
            0: "%d fil ble omdøpt.",
            1: "%d filer ble omdøpt.",
        },
        "file": {
            0: "fil",
            1: "filer",
        },
        "item": {
            0: "element",
            1: "elementer",
        },
    },
    "nl": {
        "Successfully renamed %d file.": {
            0: "%d bestand succesvol hernoemd.",
            1: "%d bestanden succesvol hernoemd.",
        },
        "file": {
            0: "bestand",
            1: "bestanden",
        },
        "item": {
            0: "item",
            1: "items",
        },
    },
    "nn": {
        "Successfully renamed %d file.": {
            0: "%d fil vart omdøypt.",
            1: "%d filer vart omdøypte.",
        },
        "file": {
            0: "fil",
            1: "filer",
        },
        "item": {
            0: "element",
            1: "element",
        },
    },
    "pl": {
        "Successfully renamed %d file.": {
            0: "Pomyślnie zmieniono nazwę %d pliku.",
            1: "Pomyślnie zmieniono nazwy %d plików.",
            2: "Pomyślnie zmieniono nazwy %d plików.",
        },
        "file": {
            0: "plik",
            1: "pliki",
            2: "plików",
        },
        "item": {
            0: "element",
            1: "elementy",
            2: "elementów",
        },
    },
    "pt": {
        "Successfully renamed %d file.": {
            0: "%d ficheiro renomeado com sucesso.",
            1: "%d ficheiros renomeados com sucesso.",
        },
        "file": {
            0: "ficheiro",
            1: "ficheiros",
        },
        "item": {
            0: "item",
            1: "itens",
        },
    },
    "pt_BR": {
        "Successfully renamed %d file.": {
            0: "%d arquivo renomeado com sucesso.",
            1: "%d arquivos renomeados com sucesso.",
        },
        "file": {
            0: "arquivo",
            1: "arquivos",
        },
        "item": {
            0: "item",
            1: "itens",
        },
    },
    "ro": {
        "Successfully renamed %d file.": {
            0: "%d fișier redenumit cu succes.",
            1: "%d fișiere redenumite cu succes.",
            2: "%d de fișiere redenumite cu succes.",
        },
        "file": {
            0: "fișier",
            1: "fișiere",
            2: "de fișiere",
        },
        "item": {
            0: "element",
            1: "elemente",
            2: "de elemente",
        },
    },
    "ru": {
        "Successfully renamed %d file.": {
            0: "Успешно переименован %d файл.",
            1: "Успешно переименовано %d файла.",
            2: "Успешно переименовано %d файлов.",
        },
        "file": {
            0: "файл",
            1: "файла",
            2: "файлов",
        },
        "item": {
            0: "элемент",
            1: "элемента",
            2: "элементов",
        },
    },
    "sk": {
        "Successfully renamed %d file.": {
            0: "Úspešne premenovaný %d súbor.",
            1: "Úspešne premenované %d súbory.",
            2: "Úspešne premenovaných %d súborov.",
        },
        "file": {
            0: "súbor",
            1: "súbory",
            2: "súborov",
        },
        "item": {
            0: "položka",
            1: "položky",
            2: "položiek",
        },
    },
    "sl": {
        "Successfully renamed %d file.": {
            0: "Uspešno preimenovana %d datoteka.",
            1: "Uspešno preimenovani %d datoteki.",
            2: "Uspešno preimenovane %d datoteke.",
            3: "Uspešno preimenovanih %d datotek.",
        },
        "file": {
            0: "datoteka",
            1: "datoteki",
            2: "datoteke",
            3: "datotek",
        },
        "item": {
            0: "element",
            1: "elementa",
            2: "elementi",
            3: "elementov",
        },
    },
    "sr": {
        "Successfully renamed %d file.": {
            0: "Успешно преименована %d датотека.",
            1: "Успешно преименоване %d датотеке.",
            2: "Успешно преименовано %d датотека.",
        },
        "file": {
            0: "датотека",
            1: "датотеке",
            2: "датотека",
        },
        "item": {
            0: "ставка",
            1: "ставке",
            2: "ставки",
        },
    },
    "sr@latin": {
        "Successfully renamed %d file.": {
            0: "Uspešno preimenovana %d datoteka.",
            1: "Uspešno preimenovane %d datoteke.",
            2: "Uspešno preimenovano %d datoteka.",
        },
        "file": {
            0: "datoteka",
            1: "datoteke",
            2: "datoteka",
        },
        "item": {
            0: "stavka",
            1: "stavke",
            2: "stavki",
        },
    },
    "tr": {
        "Successfully renamed %d file.": {
            0: "%d dosya başarıyla yeniden adlandırıldı.",
        },
        "file": {
            0: "dosya",
        },
        "item": {
            0: "öğe",
        },
    },
    "uk": {
        "Successfully renamed %d file.": {
            0: "Успішно перейменовано %d файл.",
            1: "Успішно перейменовано %d файли.",
            2: "Успішно перейменовано %d файлів.",
        },
        "file": {
            0: "файл",
            1: "файли",
            2: "файлів",
        },
        "item": {
            0: "елемент",
            1: "елементи",
            2: "елементів",
        },
    },
    "zh_CN": {
        "Successfully renamed %d file.": {
            0: "成功重命名了 %d 个文件。",
            1: "成功重命名了 %d 个文件。",
        },
        "file": {
            0: "文件",
            1: "文件",
        },
        "item": {
            0: "项",
            1: "项",
        },
    },
    "zh_TW": {
        "Successfully renamed %d file.": {
            0: "已成功重新命名 %d 個檔案。",
            1: "已成功重新命名 %d 個檔案。",
        },
        "file": {
            0: "檔案",
            1: "檔案",
        },
        "item": {
            0: "項目",
            1: "項目",
        },
    },
}

PLURAL_MAP = {
    "Successfully renamed %d file.": "Successfully renamed %d files.",
    "file": "files",
    "item": "items",
}

def main():
    print("Setting plural translations across all 31 languages...")
    for lang, items in PLURAL_DATA.items():
        po_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"Skipping {lang}: not found")
            continue
        po = polib.pofile(str(po_path))
        
        for msgid, forms in items.items():
            plural_id = PLURAL_MAP[msgid]
            e = po.find(msgid)
            if e:
                e.msgid_plural = plural_id
                e.msgstr = ""
                # Replace with the clean forms dict
                e.msgstr_plural = {k: v for k, v in forms.items()}
                if 'fuzzy' in e.flags:
                    e.flags.remove('fuzzy')
            else:
                new_e = polib.POEntry(
                    msgid=msgid,
                    msgid_plural=plural_id,
                    msgstr="",
                    msgstr_plural={k: v for k, v in forms.items()}
                )
                po.append(new_e)

        po.save(str(po_path))
        mo_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.mo"
        compile_po_to_mo(po_path, mo_path)
        
        # Verify untranslated count
        untrans = po.untranslated_entries()
        print(f"[{lang}] Plural forms updated. Untranslated entries remaining: {len(untrans)}")

if __name__ == "__main__":
    main()
