"""Curated translations for System Cleaner kept-item sizes and protection reasons across 31 locales.

Run after ``scripts.sync_catalogs``::

    PYTHONPATH=src:. conda run -n ATBCmder python -m scripts.translations_cleaner_kept_sizes
"""
from __future__ import annotations

from scripts.mine_translations import parse_po
from scripts.sync_catalogs import LOCALE_DIR, POT_PATH, sync_catalog

MESSAGES = (
    "Contains database",
    "In use by a process",
    "Cannot verify if in use",
    "Contains symbolic link",
    "Too many files",
    "No write permission",
    "Kept",
    "+%1 kept",
    "Some items kept",
    "Approximate size (partial scan or unreadable subfolders)",
    "Reclaimable: %1\nKept: %2",
    "Kept: %1 (not included in cleanup)",
    "Scan completed (%1 item(s) could not be fully verified). Select items to clean.",
    "Scan incomplete (limit reached). Select available items to clean.",
)

_ROWS = {
    "zh_CN": "包含数据库|正被进程占用|无法确认是否占用|包含符号链接|文件数量过多|无写入权限|已保留|另有 %1 保留|含保留项|估算大小（部分扫描或存在无权限子目录）|可清理：%1\n已保留：%2|已保留：%1（不参与清理）|扫描完成（%1 项未能完整核验），请选择要清理的项目。|扫描受限未能完全完成，请选择当前可清理的项目。",
    "zh_TW": "包含資料庫|正被程序佔用|無法確認是否佔用|包含符號連結|檔案數量過多|無寫入權限|已保留|另有 %1 保留|含保留項目|估算大小（部分掃描或存在無權限子資料夾）|可清理：%1\n已保留：%2|已保留：%1（不參與清理）|掃描完成（%1 項未能完整驗證），請選擇要清理的項目。|掃描受限未能完全完成，請選擇目前可清理的項目。",
    "ja": "データベースを含む|プロセスが使用中|使用中か確認できません|シンボリックリンクを含む|ファイル数が多すぎます|書き込み権限がありません|保持|他に %1 保持|保持項目あり|概算サイズ（部分スキャンまたは読み取り不可のサブフォルダあり）|削除可能: %1\n保持: %2|保持: %1（クリーンアップ対象外）|スキャン完了（%1 項目は完全に検証できませんでした）。削除する項目を選択してください。|スキャンが上限に達したため一部未完了です。利用可能な削除項目を選択してください。",
    "ko": "데이터베이스 포함|프로세스에서 사용 중|사용 중인지 확인할 수 없음|심볼릭 링크 포함|파일이 너무 많음|쓰기 권한 없음|유지됨|+%1 유지됨|유지된 항목 있음|대략적인 크기(부분 스캔 또는 읽을 수 없는 하위 폴더)|정리 가능: %1\n유지됨: %2|유지됨: %1(정리 대상 제외)|스캔 완료(%1개 항목을 완전히 검증하지 못함). 정리할 항목을 선택하세요.|스캔이 제한에 도달하여 일부만 완료되었습니다. 정리 가능한 항목을 선택하세요.",
    "de": "Enthält Datenbank|Wird von einem Prozess verwendet|Verwendung nicht überprüfbar|Enthält symbolischen Link|Zu viele Dateien|Keine Schreibberechtigung|Beibehalten|+%1 beibehalten|Einige Elemente beibehalten|Ungefähre Größe (Teilscan oder nicht lesbare Unterordner)|Bereinigbar: %1\nBeibehalten: %2|Beibehalten: %1 (nicht zur Bereinigung enthalten)|Scan abgeschlossen (%1 Element(e) konnten nicht vollständig geprüft werden). Zu bereinigende Elemente auswählen.|Scan unvollständig (Limit erreicht). Verfügbare Elemente zum Bereinigen auswählen.",
    "fr": "Contient une base de données|Utilisé par un processus|Impossible de vérifier l’utilisation|Contient un lien symbolique|Trop de fichiers|Aucune permission d’écriture|Conservé|+%1 conservés|Certains éléments conservés|Taille approximative (analyse partielle ou sous-dossiers illisibles)|Récupérable : %1\nConservé : %2|Conservé : %1 (exclu du nettoyage)|Analyse terminée (%1 élément(s) n’ont pas pu être entièrement vérifiés). Sélectionnez les éléments à nettoyer.|Analyse incomplète (limite atteinte). Sélectionnez les éléments disponibles à nettoyer.",
    "es": "Contiene una base de datos|En uso por un proceso|No se puede verificar si está en uso|Contiene un enlace simbólico|Demasiados archivos|Sin permiso de escritura|Conservado|+%1 conservados|Algunos elementos conservados|Tamaño aproximado (análisis parcial o subcarpetas ilegibles)|Recuperable: %1\nConservado: %2|Conservado: %1 (excluido de la limpieza)|Análisis completado (%1 elemento(s) no se pudieron verificar por completo). Seleccione los elementos a limpiar.|Análisis incompleto (límite alcanzado). Seleccione los elementos disponibles para limpiar.",
    "ru": "Содержит базу данных|Используется процессом|Не удалось проверить использование|Содержит символическую ссылку|Слишком много файлов|Нет прав на запись|Сохранено|+%1 сохранено|Есть сохранённые элементы|Приблизительный размер (неполное сканирование или недоступные подпапки)|К очистке: %1\nСохранено: %2|Сохранено: %1 (не участвует в очистке)|Сканирование завершено (не удалось полностью проверить %1 эл.). Выберите элементы для очистки.|Сканирование не завершено (достигнут лимит). Выберите доступные элементы для очистки.",
    "ar": "يحتوي على قاعدة بيانات|قيد الاستخدام بواسطة عملية|تعذّر التحقق من الاستخدام|يحتوي على رابط رمزي|ملفات كثيرة جداً|لا توجد صلاحية كتابة|محتفظ به|+%1 محتفظ به|توجد عناصر محتفظ بها|حجم تقريبي (فحص جزئي أو مجلدات فرعية غير قابلة للقراءة)|قابل للتنظيف: %1\nمحتفظ به: %2|محتفظ به: %1 (غير مشمول في التنظيف)|اكتمل الفحص (تعذّر التحقق الكامل من %1 عنصر). حدد العناصر المراد تنظيفها.|الفحص غير مكتمل (تم بلوغ الحد). حدد العناصر المتاحة للتنظيف.",
    "be": "Утрымлівае базу даных|Выкарыстоўваецца працэсам|Немагчыма праверыць выкарыстанне|Утрымлівае сімвальную спасылку|Занадта шмат файлаў|Няма правоў на запіс|Захавана|+%1 захавана|Ёсць захаваныя элементы|Прыблізны памер (няпоўнае сканаванне або недаступныя падпапкі)|Да ачысткі: %1\nЗахавана: %2|Захавана: %1 (не ўключана ў ачыстку)|Сканаванне завершана (%1 эл. не ўдалося цалкам праверыць). Выберыце элементы для ачысткі.|Сканаванне не завершана (дасягнуты ліміт). Выберыце даступныя элементы для ачысткі.",
    "bg": "Съдържа база данни|Използва се от процес|Не може да се провери дали се използва|Съдържа символна връзка|Твърде много файлове|Няма права за запис|Запазено|+%1 запазени|Има запазени елементи|Приблизителен размер (частично сканиране или нечетими подпапки)|За почистване: %1\nЗапазено: %2|Запазено: %1 (не се почиства)|Сканирането завърши (%1 елемент(а) не можаха да бъдат напълно проверени). Изберете елементи за почистване.|Сканирането е непълно (достигнат лимит). Изберете наличните елементи за почистване.",
    "ca": "Conté una base de dades|En ús per un procés|No es pot verificar si està en ús|Conté un enllaç simbòlic|Massa fitxers|Sense permís d’escriptura|Conservat|+%1 conservats|Alguns elements conservats|Mida aproximada (escaneig parcial o subcarpetes il·legibles)|Recuperable: %1\nConservat: %2|Conservat: %1 (exclòs de la neteja)|Escaneig completat (%1 element(s) no s’han pogut verificar del tot). Seleccioneu els elements per netejar.|Escaneig incomplet (límit assolit). Seleccioneu els elements disponibles per netejar.",
    "cs": "Obsahuje databázi|Používáno procesem|Nelze ověřit používání|Obsahuje symbolický odkaz|Příliš mnoho souborů|Bez oprávnění k zápisu|Ponecháno|+%1 ponecháno|Některé položky ponechány|Přibližná velikost (částečné skenování nebo nečitelné podsložky)|K vyčištění: %1\nPonecháno: %2|Ponecháno: %1 (nezahrnuto do čištění)|Skenování dokončeno (%1 položek se nepodařilo plně ověřit). Vyberte položky k vyčištění.|Skenování nedokončeno (dosažen limit). Vyberte dostupné položky k vyčištění.",
    "da": "Indeholder database|I brug af en proces|Kan ikke bekræfte om den er i brug|Indeholder symbolsk link|For mange filer|Ingen skriverettighed|Beholdes|+%1 beholdes|Nogle elementer beholdes|Omtrentlig størrelse (delvis scanning eller ulæselige undermapper)|Kan ryddes: %1\nBeholdes: %2|Beholdes: %1 (ikke inkluderet i oprydning)|Scanning fuldført (%1 element(er) kunne ikke bekræftes fuldt ud). Vælg elementer, der skal ryddes.|Scanning ufuldstændig (grænse nået). Vælg tilgængelige elementer til oprydning.",
    "el": "Περιέχει βάση δεδομένων|Σε χρήση από διεργασία|Αδυναμία ελέγχου χρήσης|Περιέχει συμβολικό σύνδεσμο|Πάρα πολλά αρχεία|Χωρίς δικαίωμα εγγραφής|Διατηρήθηκε|+%1 διατηρήθηκαν|Κάποια στοιχεία διατηρήθηκαν|Κατά προσέγγιση μέγεθος (μερική σάρωση ή μη αναγνώσιμοι υποφάκελοι)|Αποδεσμεύσιμο: %1\nΔιατηρημένο: %2|Διατηρήθηκε: %1 (εξαιρείται από τον καθαρισμό)|Η σάρωση ολοκληρώθηκε (%1 στοιχείο(α) δεν επαληθεύτηκαν πλήρως). Επιλέξτε στοιχεία για καθαρισμό.|Ατελής σάρωση (επιτεύχθηκε το όριο). Επιλέξτε διαθέσιμα στοιχεία για καθαρισμό.",
    "hr": "Sadrži bazu podataka|U uporabi od strane procesa|Nije moguće provjeriti koristi li se|Sadrži simboličku vezu|Previše datoteka|Nema dozvole za pisanje|Zadržano|+%1 zadržano|Neke stavke su zadržane|Približna veličina (djelomični pregled ili nečitljive podmape)|Za čišćenje: %1\nZadržano: %2|Zadržano: %1 (nije uključeno u čišćenje)|Pregled dovršen (%1 stavka/e nisu mogle biti u potpunosti provjerene). Odaberite stavke za čišćenje.|Pregled nepotpun (dosegnuto ograničenje). Odaberite dostupne stavke za čišćenje.",
    "hu": "Adatbázist tartalmaz|Folyamat használja|Használat nem ellenőrizhető|Szimbolikus linket tartalmaz|Túl sok fájl|Nincs írási jogosultság|Megtartva|+%1 megtartva|Egyes elemek megtartva|Közelítő méret (részleges vizsgálat vagy olvashatatlan almappák)|Felszabadítható: %1\nMegtartva: %2|Megtartva: %1 (kimarad a tisztításból)|Vizsgálat kész (%1 elem nem ellenőrizhető teljesen). Válassza ki a tisztítandó elemeket.|A vizsgálat hiányos (korlát elérve). Válassza ki az elérhető elemeket.",
    "it": "Contiene un database|In uso da un processo|Impossibile verificare l’utilizzo|Contiene collegamento simbolico|Troppi file|Nessun permesso di scrittura|Mantenuto|+%1 mantenuti|Alcuni elementi mantenuti|Dimensione approssimativa (scansione parziale o sottocartelle illeggibili)|Recuperabile: %1\nMantenuto: %2|Mantenuto: %1 (escluso dalla pulizia)|Scansione completata (%1 elemento/i non verificati completamente). Seleziona gli elementi da pulire.|Scansione incompleta (limite raggiunto). Seleziona gli elementi disponibili da pulire.",
    "nb": "Inneholder database|I bruk av en prosess|Kan ikke bekrefte om den er i bruk|Inneholder symbolsk lenke|For mange filer|Ingen skriverettighet|Beholdt|+%1 beholdt|Noen elementer beholdt|Omtrentlig størrelse (delvis skanning eller uleselige undermapper)|Kan ryddes: %1\nBeholdt: %2|Beholdt: %1 (ikke inkludert i opprydding)|Skanning fullført (%1 element(er) kunne ikke verifiseres fullt ut). Velg elementer som skal ryddes.|Skanning ufullstendig (grense nådd). Velg tilgjengelige elementer å rydde.",
    "nl": "Bevat database|In gebruik door een proces|Gebruik kan niet worden gecontroleerd|Bevat symbolische koppeling|Te veel bestanden|Geen schrijfrechten|Behouden|+%1 behouden|Sommige items behouden|Geschatte grootte (gedeeltelijke scan of onleesbare submappen)|Op te ruimen: %1\nBehouden: %2|Behouden: %1 (niet meegenomen bij opschoning)|Scan voltooid (%1 item(s) konden niet volledig worden geverifieerd). Selecteer items om op te ruimen.|Scan onvolledig (limiet bereikt). Selecteer beschikbare items om op te ruimen.",
    "nn": "Inneheld database|I bruk av ein prosess|Kan ikkje stadfeste om han er i bruk|Inneheld symbolsk lenkje|For mange filer|Ingen skriverett|Behalden|+%1 behaldne|Nokre element behaldne|Omtrentleg storleik (delvis skanning eller uleselege undermapper)|Kan ryddast: %1\nBehalden: %2|Behalden: %1 (ikkje teken med i oppryddinga)|Skanning fullført (%1 element kunne ikkje verifiserast fullt ut). Vel element som skal ryddast.|Skanning ufullstendig (grense nådd). Vel tilgjengelege element å rydde.",
    "pl": "Zawiera bazę danych|Używane przez proces|Nie można zweryfikować użycia|Zawiera dowiązanie symboliczne|Zbyt wiele plików|Brak uprawnień do zapisu|Zachowano|+%1 zachowano|Niektóre elementy zachowano|Przybliżony rozmiar (częściowe skanowanie lub nieczytelne podfoldery)|Do oczyszczenia: %1\nZachowano: %2|Zachowano: %1 (pominięto w czyszczeniu)|Skanowanie zakończone (nie udało się w pełni zweryfikować %1 el.). Wybierz elementy do oczyszczenia.|Skanowanie niepełne (osiągnięto limit). Wybierz dostępne elementy do oczyszczenia.",
    "pt": "Contém base de dados|Em utilização por um processo|Não foi possível verificar se está em uso|Contém ligação simbólica|Demasiados ficheiros|Sem permissão de escrita|Mantido|+%1 mantidos|Alguns itens mantidos|Tamanho aproximado (análise parcial ou subpastas ilegíveis)|Recuperável: %1\nMantido: %2|Mantido: %1 (excluído da limpeza)|Análise concluída (%1 item(ns) não puderam ser totalmente verificados). Selecione os itens a limpar.|Análise incompleta (limite atingido). Selecione os itens disponíveis para limpar.",
    "pt_BR": "Contém banco de dados|Em uso por um processo|Não foi possível verificar se está em uso|Contém link simbólico|Muitos arquivos|Sem permissão de gravação|Mantido|+%1 mantidos|Alguns itens mantidos|Tamanho aproximado (verificação parcial ou subpastas ilegíveis)|Recuperável: %1\nMantido: %2|Mantido: %1 (não incluído na limpeza)|Verificação concluída (%1 item(ns) não puderam ser totalmente verificados). Selecione os itens para limpar.|Verificação incompleta (limite atingido). Selecione os itens disponíveis para limpar.",
    "ro": "Conține bază de date|În uz de către un proces|Nu se poate verifica dacă este în uz|Conține legătură simbolică|Prea multe fișiere|Fără permisiune de scriere|Păstrat|+%1 păstrate|Unele elemente păstrate|Dimensiune aproximativă (scanare parțială sau subfoldere ilizibile)|Recuperabil: %1\nPăstrat: %2|Păstrat: %1 (exclus de la curățare)|Scanare finalizată (%1 element(e) nu au putut fi verificate complet). Selectați elementele de curățat.|Scanare incompletă (limita atinsă). Selectați elementele disponibile pentru curățare.",
    "sk": "Obsahuje databázu|Používa sa procesom|Nedá sa overiť používanie|Obsahuje symbolický odkaz|Príliš veľa súborov|Bez povolenia na zápis|Ponechané|+%1 ponechaných|Niektoré položky ponechané|Približná veľkosť (čiastočné skenovanie alebo nečitateľné podpriečinky)|Na vyčistenie: %1\nPonechané: %2|Ponechané: %1 (nezahrnuté do čistenia)|Skenovanie dokončené (%1 položiek sa nepodarilo úplne overiť). Vyberte položky na vyčistenie.|Skenovanie nedokončené (dosiahnutý limit). Vyberte dostupné položky na vyčistenie.",
    "sl": "Vsebuje podatkovno zbirko|V uporabi s strani procesa|Uporabe ni mogoče preveriti|Vsebuje simbolno povezavo|Preveč datotek|Brez dovoljenja za pisanje|Ohranjeno|+%1 ohranjenih|Nekatere postavke ohranjene|Približna velikost (delno pregledovanje ali neberljive podmape)|Za čiščenje: %1\nOhranjeno: %2|Ohranjeno: %1 (izključeno iz čiščenja)|Pregled končan (%1 postavk ni bilo mogoče v celoti preveriti). Izberite postavke za čiščenje.|Pregled nepopoln (dosežena omejitev). Izberite razpoložljive postavke za čiščenje.",
    "sr": "Садржи базу података|Користи га процес|Није могуће проверити да ли се користи|Садржи симболичку везу|Превише датотека|Нема дозволе за писање|Задржано|+%1 задржано|Неке ставке су задржане|Приближна величина (делимичан преглед или нечитљиве подфасцикле)|За чишћење: %1\nЗадржано: %2|Задржано: %1 (није укључено у чишћење)|Преглед завршен (%1 ставка/е није било могуће у потпуности проверити). Изаберите ставке за чишћење.|Преглед непотпун (достигнуто ограничење). Изаберите доступне ставке за чишћење.",
    "sr@latin": "Sadrži bazu podataka|Koristi ga proces|Nije moguće proveriti da li se koristi|Sadrži simboličku vezu|Previše datoteka|Nema dozvole za pisanje|Zadržano|+%1 zadržano|Neke stavke su zadržane|Približna veličina (delimičan pregled ili nečitljive podfascikle)|Za čišćenje: %1\nZadržano: %2|Zadržano: %1 (nije uključeno u čišćenje)|Pregled završen (%1 stavka/e nije bilo moguće u potpunosti proveriti). Izaberite stavke za čišćenje.|Pregled nepotpun (dostignuto ograničenje). Izaberite dostupne stavke za čišćenje.",
    "tr": "Veritabanı içeriyor|Bir işlem tarafından kullanılıyor|Kullanımda olup olmadığı doğrulanamıyor|Sembolik bağlantı içeriyor|Çok fazla dosya|Yazma izni yok|Korundu|+%1 korundu|Bazı öğeler korundu|Yaklaşık boyut (kısmi tarama veya okunamayan alt klasörler)|Temizlenebilir: %1\nKorunan: %2|Korunan: %1 (temizliğe dahil değil)|Tarama tamamlandı (%1 öğe tam olarak doğrulanamadı). Temizlenecek öğeleri seçin.|Tarama eksik kaldı (sınıra ulaşıldı). Temizlenecek kullanılabilir öğeleri seçin.",
    "uk": "Містить базу даних|Використовується процесом|Неможливо перевірити використання|Містить символьне посилання|Занадто багато файлів|Немає дозволу на запис|Збережено|+%1 збережено|Є збережені елементи|Приблизний розмір (часткове сканування або недоступні підтеки)|До очищення: %1\nЗбережено: %2|Збережено: %1 (не входить до очищення)|Сканування завершено (%1 ел. не вдалося повністю перевірити). Виберіть елементи для очищення.|Сканування неповне (досягнуто ліміт). Виберіть доступні елементи для очищення.",
}

TRANSLATIONS: dict[str, dict[str, str]] = {}
for _language, _row in _ROWS.items():
    _values = _row.split("|")
    if len(_values) != len(MESSAGES):
        raise ValueError(f"Incomplete translations for {_language}: expected {len(MESSAGES)}, got {len(_values)}")
    TRANSLATIONS[_language] = dict(zip(MESSAGES, _values, strict=True))


def main() -> None:
    """Apply curated translations to all 31 catalogs and recompile .mo files."""
    template = parse_po(POT_PATH)
    template.pop("", None)
    for lang, mapping in sorted(TRANSLATIONS.items()):
        for msgid, msgstr in mapping.items():
            assert msgstr != msgid and msgstr.strip(), (lang, msgid, msgstr)
            for ph in ("%1", "%2", "\n"):
                assert msgstr.count(ph) == msgid.count(ph), (lang, msgid, msgstr)
        po_path = LOCALE_DIR / lang / "LC_MESSAGES" / "atbcmder.po"
        print(f"[{lang:8}] updated {sync_catalog(po_path, template, mapping)}")


if __name__ == "__main__":
    main()
