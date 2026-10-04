#!/usr/bin/env python3
"""
Complete remaining 7 untranslated strings across all 31 languages
to achieve 100.0% internationalization coverage repository-wide.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo
from scripts.sync_all_translations import validate_and_fix_placeholders

loc_dir = REPO_ROOT / "src/atbcmder/locale"
all_locales = sorted([d.name for d in loc_dir.iterdir() if d.is_dir() and d.name != "__pycache__"])

REMAINING_STRINGS = {
    "Deep Scan": {
        "zh_CN": "深度扫描",
        "zh_TW": "深度掃描",
        "ja": "詳細スキャン",
        "ko": "정밀 검사",
        "de": "Tiefenscan",
        "fr": "Analyse approfondie",
        "ru": "Глубокое сканирование",
        "es": "Análisis profundo",
        "it": "Scansione approfondita",
        "pt": "Verificação profunda",
        "pt_BR": "Verificação profunda",
        "nl": "Diepe scan",
        "pl": "Głębokie skanowanie",
        "cs": "Hloubková kontrola",
        "sk": "Hĺbková kontrola",
        "hu": "Mélykeresés",
        "da": "Dybdegående scanning",
        "nb": "Dyp skanning",
        "nn": "Dyp skanning",
        "uk": "Глибоке сканування",
        "be": "Глыбокае сканіраванне",
        "bg": "Дълбоко сканиране",
        "ro": "Scanare aprofundată",
        "hr": "Duboko skeniranje",
        "sl": "Globinsko pregledovanje",
        "sr": "Дубоко скенирање",
        "sr@latin": "Duboko skeniranje",
        "el": "Βαθιά σάρωση",
        "tr": "Derin Tarama",
        "ar": "فحص عميق",
        "ca": "Escaneig en profunditat"
    },
    "Feed to listbox": {
        "zh_CN": "在面板中列出",
        "zh_TW": "在面板中列出",
        "ja": "パネルに送る",
        "ko": "목록으로 보내기",
        "de": "In Liste übernehmen",
        "fr": "Transférer à la liste",
        "ru": "Вывести на панель",
        "es": "Enviar a la lista",
        "it": "Invia all'elenco",
        "pt": "Exportar para lista",
        "pt_BR": "Exportar para lista",
        "nl": "Naar lijstvenster uitvoeren",
        "pl": "Przekaż do listy",
        "cs": "Předat do seznamu",
        "sk": "Odoslať do zoznamu",
        "hu": "Átadás a listának",
        "da": "Overfør til liste",
        "nb": "Overfør til liste",
        "nn": "Overfør til liste",
        "uk": "Вивести на панель",
        "be": "Вывесці на панэль",
        "bg": "Прехвърли в списък",
        "ro": "Exportă în listă",
        "hr": "Proslijedi u popis",
        "sl": "Prenesi na seznam",
        "sr": "Пренеси на панел",
        "sr@latin": "Prenesi na panel",
        "el": "Εξαγωγή στη λίστα",
        "tr": "Listeye Aktar",
        "ar": "تصدير إلى القائمة",
        "ca": "Exporta a la llista"
    },
    "Key": {
        "zh_CN": "按键",
        "zh_TW": "按鍵",
        "ja": "キー",
        "ko": "키",
        "de": "Taste",
        "fr": "Touche",
        "ru": "Клавиша",
        "es": "Tecla",
        "it": "Tasto",
        "pt": "Tecla",
        "pt_BR": "Tecla",
        "nl": "Toets",
        "pl": "Klawisz",
        "cs": "Klávesa",
        "sk": "Kláves",
        "hu": "Billentyű",
        "da": "Tast",
        "nb": "Tast",
        "nn": "Tast",
        "uk": "Клавіша",
        "be": "Клавіша",
        "bg": "Клавиш",
        "ro": "Tastă",
        "hr": "Tipka",
        "sl": "Tipka",
        "sr": "Тастер",
        "sr@latin": "Taster",
        "el": "Πλήκτρο",
        "tr": "Tuş",
        "ar": "المفتاح",
        "ca": "Tecla"
    },
    "Stop Search": {
        "zh_CN": "停止搜索",
        "zh_TW": "停止搜尋",
        "ja": "検索を停止",
        "ko": "검색 중지",
        "de": "Suche anhalten",
        "fr": "Arrêter la recherche",
        "ru": "Остановить поиск",
        "es": "Detener búsqueda",
        "it": "Interrompi ricerca",
        "pt": "Parar pesquisa",
        "pt_BR": "Parar pesquisa",
        "nl": "Zoeken stoppen",
        "pl": "Zatrzymaj wyszukiwanie",
        "cs": "Zastavit hledání",
        "sk": "Zastaviť hľadanie",
        "hu": "Keresés leállítása",
        "da": "Stop søgning",
        "nb": "Stopp søk",
        "nn": "Stopp søk",
        "uk": "Зупинити пошук",
        "be": "Спыніць пошук",
        "bg": "Спри търсенето",
        "ro": "Oprește căutarea",
        "hr": "Zaustavi pretraživanje",
        "sl": "Ustavi iskanje",
        "sr": "Заустави претрагу",
        "sr@latin": "Zaustavi pretragu",
        "el": "Διακοπή αναζήτησης",
        "tr": "Aramayı Durdur",
        "ar": "إيقاف البحث",
        "ca": "Atura la cerca"
    },
    "Successfully renamed %d file.": {
        "zh_CN": "成功重命名了 %d 个文件。",
        "zh_TW": "已成功重新命名 %d 個檔案。",
        "ja": "%d 件のファイル名を変更しました。",
        "ko": "%d개 파일의 이름을 변경했습니다。",
        "de": "%d Datei erfolgreich umbenannt.",
        "fr": "%d fichier renommé avec succès.",
        "ru": "Успешно переименован %d файл.",
        "es": "%d archivo renombrado con éxito.",
        "it": "%d file rinominato con successo.",
        "pt": "%d arquivo renomeado com sucesso.",
        "pt_BR": "%d arquivo renomeado com sucesso.",
        "nl": "%d bestand succesvol hernoemd.",
        "pl": "Pomyślnie zmieniono nazwę %d pliku.",
        "cs": "Úspěšně přejmenován %d soubor.",
        "sk": "Úspešne premenovaný %d súbor.",
        "hu": "%d fájl sikeresen átnevezve.",
        "da": "%d fil omdøbt.",
        "nb": "%d fil ble omdøpt.",
        "nn": "%d fil ble omdøpt.",
        "uk": "Успішно перейменовано %d файл.",
        "be": "Паспяхова перайменаваны %d файл.",
        "bg": "Успешно преименуван %d файл.",
        "ro": "%d fișier redenumit cu succes.",
        "hr": "Uspješno preimenovana %d datoteka.",
        "sl": "Uspešno preimenovana %d datoteka.",
        "sr": "Успешно преименована %d датотека.",
        "sr@latin": "Uspešno preimenovana %d datoteka.",
        "el": "Μετονομάστηκε επιτυχώς %d αρχείο.",
        "tr": "%d dosya başarıyla yeniden adlandırıldı.",
        "ar": "تمت إعادة تسمية %d ملف بنجاح.",
        "ca": "%d fitxer rebatejat amb èxit."
    },
    "file": {
        "zh_CN": "文件",
        "zh_TW": "檔案",
        "ja": "ファイル",
        "ko": "파일",
        "de": "Datei",
        "fr": "Fichier",
        "ru": "Файл",
        "es": "Archivo",
        "it": "File",
        "pt": "Arquivo",
        "pt_BR": "Arquivo",
        "nl": "Bestand",
        "pl": "Plik",
        "cs": "Soubor",
        "sk": "Súbor",
        "hu": "Fájl",
        "da": "Fil",
        "nb": "Fil",
        "nn": "Fil",
        "uk": "Файл",
        "be": "Файл",
        "bg": "Файл",
        "ro": "Fișier",
        "hr": "Datoteka",
        "sl": "Datoteka",
        "sr": "Датотека",
        "sr@latin": "Datoteka",
        "el": "Αρχείο",
        "tr": "Dosya",
        "ar": "ملف",
        "ca": "Fitxer"
    },
    "item": {
        "zh_CN": "项",
        "zh_TW": "項目",
        "ja": "項目",
        "ko": "항목",
        "de": "Element",
        "fr": "Élément",
        "ru": "Элемент",
        "es": "Elemento",
        "it": "Elemento",
        "pt": "Item",
        "pt_BR": "Item",
        "nl": "Item",
        "pl": "Element",
        "cs": "Položka",
        "sk": "Položka",
        "hu": "Elem",
        "da": "Element",
        "nb": "Element",
        "nn": "Element",
        "uk": "Елемент",
        "be": "Элемент",
        "bg": "Елемент",
        "ro": "Element",
        "hr": "Stavka",
        "sl": "Element",
        "sr": "Ставка",
        "sr@latin": "Stavka",
        "el": "Στοιχείο",
        "tr": "Öğe",
        "ar": "عنصر",
        "ca": "Element"
    }
}

def main():
    print(f"Applying final 7 strings across all {len(all_locales)} languages to achieve 100% coverage...")
    for loc in all_locales:
        po_path = loc_dir / loc / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            continue
        po = polib.pofile(str(po_path))
        count = 0
        for msgid, translations in REMAINING_STRINGS.items():
            if loc in translations:
                target_str = translations[loc]
                valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
                if not valid:
                    print(f"ERROR: Placeholder mismatch for [{loc}] {msgid} -> {target_str}")
                    sys.exit(1)
                e = po.find(msgid)
                if e:
                    if not e.msgstr or e.msgstr != safe_str:
                        e.msgstr = safe_str
                        if 'fuzzy' in e.flags:
                            e.flags.remove('fuzzy')
                        count += 1
                else:
                    new_e = polib.POEntry(msgid=msgid, msgstr=safe_str)
                    po.append(new_e)
                    count += 1

        po.save(str(po_path))
        
        # Compile MO
        mo_path = loc_dir / loc / "LC_MESSAGES" / "atbcmder.mo"
        compile_po_to_mo(po_path, mo_path)
        print(f"[{loc}] Completed {count} entries -> 100% covered")

if __name__ == "__main__":
    main()
