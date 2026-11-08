#!/usr/bin/env python3
"""Add issue #178 quick-search filter-only strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/options/page_quicksearch.py"

IDS = [
    "Only show matching files/directories (Filter mode)",
    "Quick search hides non-matching items, so Select All, Copy, Move and Pack act only on the matches",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["إظهار الملفات/المجلدات المطابقة فقط (وضع التصفية)", "يُخفي البحث السريع العناصر غير المطابقة، فتقتصر أوامر تحديد الكل والنسخ والنقل والضغط على النتائج المطابقة"],
    "be": ["Паказваць толькі адпаведныя файлы/каталогі (рэжым фільтра)", "Хуткі пошук хавае неадпаведныя элементы, таму «Вылучыць усё», капіяванне, перамяшчэнне і пакаванне закранаюць толькі знойдзенае"],
    "bg": ["Показване само на съвпадащите файлове/папки (режим на филтър)", "Бързото търсене скрива несъвпадащите елементи, така че „Маркиране на всичко“, копиране, преместване и архивиране засягат само съвпаденията"],
    "ca": ["Mostra només els fitxers/carpetes coincidents (mode filtre)", "La cerca ràpida amaga els elements que no coincideixen, de manera que Selecciona-ho tot, Copia, Mou i Empaqueta només actuen sobre les coincidències"],
    "cs": ["Zobrazit jen odpovídající soubory/složky (režim filtru)", "Rychlé hledání skryje neodpovídající položky, takže Vybrat vše, Kopírovat, Přesunout a Zabalit pracují jen se shodami"],
    "da": ["Vis kun matchende filer/mapper (filtertilstand)", "Hurtigsøgning skjuler elementer, der ikke matcher, så Markér alt, Kopiér, Flyt og Pak kun virker på resultaterne"],
    "de": ["Nur passende Dateien/Ordner anzeigen (Filtermodus)", "Die Schnellsuche blendet nicht passende Einträge aus, sodass Alles auswählen, Kopieren, Verschieben und Packen nur die Treffer betreffen"],
    "el": ["Εμφάνιση μόνο των αρχείων/φακέλων που ταιριάζουν (λειτουργία φίλτρου)", "Η γρήγορη αναζήτηση κρύβει τα στοιχεία που δεν ταιριάζουν, ώστε η Επιλογή όλων, η Αντιγραφή, η Μετακίνηση και η Συμπίεση να αφορούν μόνο τα αποτελέσματα"],
    "es": ["Mostrar solo los archivos/carpetas coincidentes (modo filtro)", "La búsqueda rápida oculta los elementos que no coinciden, de modo que Seleccionar todo, Copiar, Mover y Comprimir solo actúan sobre las coincidencias"],
    "fr": ["Afficher uniquement les fichiers/dossiers correspondants (mode filtre)", "La recherche rapide masque les éléments non correspondants : Tout sélectionner, Copier, Déplacer et Compresser ne portent alors que sur les résultats"],
    "hr": ["Prikaži samo odgovarajuće datoteke/mape (način filtra)", "Brzo pretraživanje skriva stavke koje ne odgovaraju, pa Odaberi sve, Kopiraj, Premjesti i Zapakiraj djeluju samo na pogotke"],
    "hu": ["Csak az egyező fájlok/mappák megjelenítése (szűrő mód)", "A gyorskeresés elrejti a nem egyező elemeket, így az Összes kijelölése, a Másolás, az Áthelyezés és a Tömörítés csak a találatokra vonatkozik"],
    "it": ["Mostra solo i file/le cartelle corrispondenti (modalità filtro)", "La ricerca rapida nasconde gli elementi non corrispondenti, così Seleziona tutto, Copia, Sposta e Comprimi agiscono solo sui risultati"],
    "ja": ["一致するファイル/フォルダーのみ表示 (フィルターモード)", "クイック検索で一致しない項目を非表示にし、すべて選択・コピー・移動・圧縮を一致した項目だけに適用します"],
    "ko": ["일치하는 파일/폴더만 표시 (필터 모드)", "빠른 검색 시 일치하지 않는 항목을 숨겨 모두 선택, 복사, 이동, 압축이 일치 항목에만 적용됩니다"],
    "nb": ["Vis bare samsvarende filer/mapper (filtermodus)", "Hurtigsøk skjuler elementer som ikke samsvarer, slik at Merk alt, Kopier, Flytt og Pakk bare gjelder treffene"],
    "nl": ["Alleen overeenkomende bestanden/mappen tonen (filtermodus)", "Snel zoeken verbergt niet-overeenkomende items, zodat Alles selecteren, Kopiëren, Verplaatsen en Inpakken alleen op de treffers werken"],
    "nn": ["Vis berre samsvarande filer/mapper (filtermodus)", "Snøggsøk gøymer element som ikkje samsvarar, slik at Merk alt, Kopier, Flytt og Pakk berre gjeld treffa"],
    "pl": ["Pokazuj tylko pasujące pliki/foldery (tryb filtra)", "Szybkie wyszukiwanie ukrywa niepasujące elementy, dzięki czemu Zaznacz wszystko, Kopiuj, Przenieś i Spakuj dotyczą tylko trafień"],
    "pt": ["Mostrar apenas ficheiros/pastas correspondentes (modo de filtro)", "A pesquisa rápida oculta os itens que não correspondem, para que Selecionar tudo, Copiar, Mover e Comprimir atuem apenas sobre as correspondências"],
    "pt_BR": ["Mostrar apenas arquivos/pastas correspondentes (modo filtro)", "A busca rápida oculta os itens que não correspondem, para que Selecionar tudo, Copiar, Mover e Compactar atuem só nos resultados"],
    "ro": ["Afișează doar fișierele/dosarele potrivite (mod filtru)", "Căutarea rapidă ascunde elementele care nu se potrivesc, astfel încât Selectează tot, Copiază, Mută și Arhivează acționează doar asupra potrivirilor"],
    "ru": ["Показывать только подходящие файлы/папки (режим фильтра)", "Быстрый поиск скрывает неподходящие элементы, поэтому «Выделить всё», копирование, перемещение и упаковка затрагивают только найденное"],
    "sk": ["Zobraziť len zodpovedajúce súbory/priečinky (režim filtra)", "Rýchle hľadanie skryje nezodpovedajúce položky, takže Vybrať všetko, Kopírovať, Presunúť a Zbaliť pracujú len so zhodami"],
    "sl": ["Prikaži samo ujemajoče se datoteke/mape (način filtra)", "Hitro iskanje skrije neujemajoče se elemente, zato Izberi vse, Kopiraj, Premakni in Zapakiraj delujejo le na zadetkih"],
    "sr": ["Прикажи само одговарајуће датотеке/фасцикле (режим филтера)", "Брза претрага сакрива ставке које се не поклапају, па Изабери све, Копирај, Премести и Запакуј делују само на поготке"],
    "sr@latin": ["Prikaži samo odgovarajuće datoteke/fascikle (režim filtera)", "Brza pretraga sakriva stavke koje se ne poklapaju, pa Izaberi sve, Kopiraj, Premesti i Zapakuj deluju samo na pogotke"],
    "tr": ["Yalnızca eşleşen dosyaları/klasörleri göster (filtre modu)", "Hızlı arama eşleşmeyen öğeleri gizler; böylece Tümünü seç, Kopyala, Taşı ve Paketle yalnızca eşleşenlere uygulanır"],
    "uk": ["Показувати лише відповідні файли/теки (режим фільтра)", "Швидкий пошук приховує невідповідні елементи, тож «Виділити все», копіювання, переміщення й пакування стосуються лише знайденого"],
    "zh_CN": ["仅显示符合搜索条件的文件/文件夹（过滤模式）", "快速搜索时隐藏不匹配的项目，全选、复制、移动和压缩只作用于匹配结果"],
    "zh_TW": ["僅顯示符合搜尋條件的檔案/資料夾（篩選模式）", "快速搜尋時隱藏不符合的項目，全選、複製、移動與壓縮只套用於符合的結果"],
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
