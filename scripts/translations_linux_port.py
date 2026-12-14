"""Curated translations for the Linux port strings (Epic #420, #421-#427) in every catalog.

Run ``python -m scripts.translations_linux_port`` after ``scripts.sync_catalogs`` to write these
msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty msgstrs are filled;
existing translations are never overwritten. ``sr@latin`` is transliterated from ``sr``.

Each row lists the messages in ``MSGIDS`` order, except the two plain "Get ATBCmder for macOS"
forms, which are derived from the menu form by dropping its mnemonic and ellipsis. The Linux
Connection Manager tooltip and tutorial step reuse each catalog's existing macOS wording, with
Samba/SMB and Finder color tags taken out (see ``_derived``).
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.translations_rar_support import _ENTRY_RE, _decode, _msgstr

MSGIDS = (
    "%s is not available on Linux.",
    "A modern, keyboard-native dual-pane file manager.",
    "AirDrop",
    "Clean System",
    "Feature Unavailable",
    "Get ATBCmder for &macOS...",
    "License: Free Edition for Linux",
    "No terminal emulator was found on this system.",
    "Not available on Linux",
    "Samba connections are not available on Linux yet.",
    "Show in File Manager",
    "This file has no embedded preview that can be shown on Linux.",
    "Uninstall App",
)

GET_MACOS_MENU = "Get ATBCmder for &macOS..."
GET_MACOS_PLAIN = ("Get ATBCmder for macOS", "Get ATBCmder for macOS...")

CONNECTIONS_MACOS = "Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/Samba connections."
CONNECTIONS_LINUX = "Connection Manager.\n\nAdd, edit, delete and connect to saved FTP/SFTP/WebDAV connections."
TUTORIAL_MACOS = (
    "Explore more features: File Archiving (File → Pack Files...), Full-Text Search (Commands → "
    "Search... or Alt+F7), Folder Sync (Commands → Synchronize dirs...), Remote & Cloud Drives "
    "(Network → Manage Connections... for FTP/SFTP/SMB/WebDAV/Google Drive/Dropbox), and Custom "
    "Columns & Finder Color Tags (Configuration → Preferences...). Visit "
    '<a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
)
TUTORIAL_LINUX = (
    "Explore more features: File Archiving (File → Pack Files...), Full-Text Search (Commands → "
    "Search... or Alt+F7), Folder Sync (Commands → Synchronize dirs...), Remote & Cloud Drives "
    "(Network → Manage Connections... for FTP/SFTP/WebDAV/Google Drive/Dropbox), and Custom "
    "Columns (Configuration → Preferences...). Visit "
    '<a href="https://cmder.aitobox.com">cmder.aitobox.com</a> for guides.'
)

# Each catalog's wording of "Custom Columns & Finder Color Tags" and of "Custom Columns" alone.
CUSTOM_COLUMNS: dict[str, tuple[str, str]] = {
    "ar": ("والأعمدة المخصصة وعلامات ألوان Finder", "والأعمدة المخصصة"),
    "be": ("наладжвальныя слупкі і каляровыя тэгі Finder", "наладжвальныя слупкі"),
    "bg": ("потребителски колони и цветни етикети на Finder", "потребителски колони"),
    "ca": ("Columnes personalitzades i Etiquetes de color del Finder", "Columnes personalitzades"),
    "cs": ("vlastní sloupce a barevné štítky Finderu", "vlastní sloupce"),
    "da": ("Brugerdefinerede kolonner og Finder-farvemærker", "Brugerdefinerede kolonner"),
    "de": ("benutzerdefinierte Spalten & Finder-Farbtags", "benutzerdefinierte Spalten"),
    "el": ("Προσαρμοσμένες στήλες & Ετικέτες χρώματος Finder", "Προσαρμοσμένες στήλες"),
    "es": ("columnas personalizadas y etiquetas de color de Finder", "columnas personalizadas"),
    "fr": ("colonnes personnalisées & tags Finder", "colonnes personnalisées"),
    "hr": ("prilagođeni stupci i oznake boja Findera", "prilagođeni stupci"),
    "hu": ("Egyéni oszlopok és Finder-színcímkék", "Egyéni oszlopok"),
    "it": ("colonne personalizzate e tag colore Finder", "colonne personalizzate"),
    "ja": ("カスタム列＆Finder カラータグ", "カスタム列"),
    "ko": ("사용자 지정 열 및 Finder 색상 태그", "사용자 지정 열"),
    "nb": ("Egendefinerte kolonner og Finder-fargeetiketter", "Egendefinerte kolonner"),
    "nl": ("Aangepaste kolommen en Finder-kleurtags", "Aangepaste kolommen"),
    "nn": ("Eigendefinerte kolonnar og Finder-fargeetikettar", "Eigendefinerte kolonnar"),
    "pl": ("kolumny użytkownika i kolorowe tagi Findera", "kolumny użytkownika"),
    "pt": ("colunas personalizadas e etiquetas de cor do Finder", "colunas personalizadas"),
    "pt_BR": ("colunas personalizadas e etiquetas de cor do Finder", "colunas personalizadas"),
    "ro": ("Coloane personalizate și Etichete de culoare Finder", "Coloane personalizate"),
    "ru": ("настраиваемые столбцы и цветные теги Finder", "настраиваемые столбцы"),
    "sk": ("vlastné stĺpce a farebné značky Findera", "vlastné stĺpce"),
    "sl": ("stolpci po meri in barvne oznake Finderja", "stolpci po meri"),
    "sr": ("прилагођене колоне и ознаке боја за Finder", "прилагођене колоне"),
    "sr@latin": ("prilagođene kolone i oznake boja za Finder", "prilagođene kolone"),
    "tr": ("Özel Sütunlar ile Finder Renk Etiketleri", "Özel Sütunlar"),
    "uk": ("власні стовпці та кольорові теги Finder", "власні стовпці"),
    "zh_CN": ("自定义列与 Finder 颜色标签", "自定义列"),
    "zh_TW": ("自訂欄位與 Finder 顏色標籤", "自訂欄位"),
}

ROWS: dict[str, tuple[str, ...]] = {
    "zh_CN": (
        "%s 在 Linux 上不可用。",
        "一款现代化、以键盘操作为核心的双面板文件管理器。",
        "AirDrop",
        "清理系统",
        "功能不可用",
        "获取 macOS 版 ATBCmder(&M)...",
        "许可证：Linux 免费版",
        "在此系统上未找到终端模拟器。",
        "在 Linux 上不可用",
        "Samba 连接暂不支持 Linux。",
        "在文件管理器中显示",
        "此文件没有可在 Linux 上显示的内嵌预览。",
        "卸载应用",
    ),
    "zh_TW": (
        "%s 在 Linux 上無法使用。",
        "一款現代化、以鍵盤操作為核心的雙面板檔案管理器。",
        "AirDrop",
        "清理系統",
        "功能無法使用",
        "取得 macOS 版 ATBCmder(&M)...",
        "授權：Linux 免費版",
        "在此系統上找不到終端機模擬器。",
        "在 Linux 上無法使用",
        "Samba 連線尚不支援 Linux。",
        "在檔案管理器中顯示",
        "此檔案沒有可在 Linux 上顯示的內嵌預覽。",
        "解除安裝 App",
    ),
    "ja": (
        "%s は Linux では利用できません。",
        "キーボード操作に特化したモダンな 2 ペイン型ファイルマネージャー。",
        "AirDrop",
        "システムをクリーンアップ",
        "利用できない機能",
        "&macOS 版 ATBCmder を入手...",
        "ライセンス: Linux 向け無料版",
        "このシステムには端末エミュレーターが見つかりませんでした。",
        "Linux では利用できません",
        "Samba 接続は Linux ではまだ利用できません。",
        "ファイルマネージャーで表示",
        "このファイルには Linux で表示できる埋め込みプレビューがありません。",
        "アプリをアンインストール",
    ),
    "ko": (
        "%s은(는) Linux에서 사용할 수 없습니다.",
        "키보드 중심의 현대적인 듀얼 패널 파일 관리자입니다.",
        "AirDrop",
        "시스템 정리",
        "사용할 수 없는 기능",
        "&macOS용 ATBCmder 받기...",
        "라이선스: Linux용 무료 에디션",
        "이 시스템에서 터미널 에뮬레이터를 찾을 수 없습니다.",
        "Linux에서 사용할 수 없음",
        "Samba 연결은 아직 Linux에서 사용할 수 없습니다.",
        "파일 관리자에서 보기",
        "이 파일에는 Linux에서 표시할 수 있는 내장 미리보기가 없습니다.",
        "앱 제거",
    ),
    "de": (
        "%s ist unter Linux nicht verfügbar.",
        "Ein moderner, tastaturorientierter Dateimanager mit zwei Fenstern.",
        "AirDrop",
        "System bereinigen",
        "Funktion nicht verfügbar",
        "ATBCmder für &macOS holen...",
        "Lizenz: Kostenlose Edition für Linux",
        "Auf diesem System wurde kein Terminalemulator gefunden.",
        "Unter Linux nicht verfügbar",
        "Samba-Verbindungen sind unter Linux noch nicht verfügbar.",
        "Im Dateimanager anzeigen",
        "Diese Datei enthält keine eingebettete Vorschau, die unter Linux angezeigt werden kann.",
        "App deinstallieren",
    ),
    "fr": (
        "%s n'est pas disponible sous Linux.",
        "Un gestionnaire de fichiers moderne à double volet, pensé pour le clavier.",
        "AirDrop",
        "Nettoyer le système",
        "Fonctionnalité indisponible",
        "Obtenir ATBCmder pour &macOS...",
        "Licence : édition gratuite pour Linux",
        "Aucun émulateur de terminal n'a été trouvé sur ce système.",
        "Non disponible sous Linux",
        "Les connexions Samba ne sont pas encore disponibles sous Linux.",
        "Afficher dans le gestionnaire de fichiers",
        "Ce fichier ne contient aucun aperçu intégré pouvant être affiché sous Linux.",
        "Désinstaller l'app",
    ),
    "es": (
        "%s no está disponible en Linux.",
        "Un gestor de archivos moderno de doble panel pensado para el teclado.",
        "AirDrop",
        "Limpiar sistema",
        "Función no disponible",
        "Obtener ATBCmder para &macOS...",
        "Licencia: edición gratuita para Linux",
        "No se encontró ningún emulador de terminal en este sistema.",
        "No disponible en Linux",
        "Las conexiones Samba aún no están disponibles en Linux.",
        "Mostrar en el gestor de archivos",
        "Este archivo no tiene una vista previa incrustada que se pueda mostrar en Linux.",
        "Desinstalar aplicación",
    ),
    "it": (
        "%s non è disponibile su Linux.",
        "Un moderno file manager a doppio pannello pensato per la tastiera.",
        "AirDrop",
        "Pulisci sistema",
        "Funzione non disponibile",
        "Ottieni ATBCmder per &macOS...",
        "Licenza: edizione gratuita per Linux",
        "Nessun emulatore di terminale trovato su questo sistema.",
        "Non disponibile su Linux",
        "Le connessioni Samba non sono ancora disponibili su Linux.",
        "Mostra nel file manager",
        "Questo file non contiene un'anteprima incorporata visualizzabile su Linux.",
        "Disinstalla app",
    ),
    "pt": (
        "%s não está disponível no Linux.",
        "Um gestor de ficheiros moderno de painel duplo, pensado para o teclado.",
        "AirDrop",
        "Limpar sistema",
        "Funcionalidade indisponível",
        "Obter o ATBCmder para &macOS...",
        "Licença: edição gratuita para Linux",
        "Não foi encontrado nenhum emulador de terminal neste sistema.",
        "Indisponível no Linux",
        "As ligações Samba ainda não estão disponíveis no Linux.",
        "Mostrar no gestor de ficheiros",
        "Este ficheiro não tem uma pré-visualização incorporada que possa ser mostrada no Linux.",
        "Desinstalar aplicação",
    ),
    "pt_BR": (
        "%s não está disponível no Linux.",
        "Um gerenciador de arquivos moderno de painel duplo, feito para o teclado.",
        "AirDrop",
        "Limpar sistema",
        "Recurso indisponível",
        "Obter o ATBCmder para &macOS...",
        "Licença: edição gratuita para Linux",
        "Nenhum emulador de terminal foi encontrado neste sistema.",
        "Indisponível no Linux",
        "As conexões Samba ainda não estão disponíveis no Linux.",
        "Mostrar no gerenciador de arquivos",
        "Este arquivo não tem uma pré-visualização incorporada que possa ser exibida no Linux.",
        "Desinstalar app",
    ),
    "ru": (
        "Функция «%s» недоступна в Linux.",
        "Современный двухпанельный файловый менеджер для работы с клавиатуры.",
        "AirDrop",
        "Очистка системы",
        "Функция недоступна",
        "Получить ATBCmder для &macOS...",
        "Лицензия: бесплатная версия для Linux",
        "В системе не найден эмулятор терминала.",
        "Недоступно в Linux",
        "Подключения Samba пока недоступны в Linux.",
        "Показать в файловом менеджере",
        "В этом файле нет встроенного предпросмотра, который можно показать в Linux.",
        "Удалить приложение",
    ),
    "uk": (
        "Функція «%s» недоступна в Linux.",
        "Сучасний двопанельний файловий менеджер для роботи з клавіатури.",
        "AirDrop",
        "Очищення системи",
        "Функція недоступна",
        "Отримати ATBCmder для &macOS...",
        "Ліцензія: безкоштовна версія для Linux",
        "У системі не знайдено емулятора термінала.",
        "Недоступно в Linux",
        "Підключення Samba поки що недоступні в Linux.",
        "Показати у файловому менеджері",
        "Цей файл не має вбудованого попереднього перегляду, який можна показати в Linux.",
        "Видалити програму",
    ),
    "be": (
        "Функцыя «%s» недаступная ў Linux.",
        "Сучасны двухпанэльны файлавы менеджар для працы з клавіятуры.",
        "AirDrop",
        "Ачыстка сістэмы",
        "Функцыя недаступная",
        "Атрымаць ATBCmder для &macOS...",
        "Ліцэнзія: бясплатная версія для Linux",
        "У сістэме не знойдзены эмулятар тэрмінала.",
        "Недаступна ў Linux",
        "Злучэнні Samba пакуль недаступныя ў Linux.",
        "Паказаць у файлавым менеджары",
        "Гэты файл не мае ўбудаванага папярэдняга прагляду, які можна паказаць у Linux.",
        "Выдаліць праграму",
    ),
    "bg": (
        "Функцията „%s“ не е налична в Linux.",
        "Модерен двупанелен файлов мениджър, създаден за работа с клавиатура.",
        "AirDrop",
        "Почистване на системата",
        "Функцията не е налична",
        "Изтеглете ATBCmder за &macOS...",
        "Лиценз: безплатно издание за Linux",
        "В тази система не е намерен терминален емулатор.",
        "Не е налично в Linux",
        "Връзките Samba все още не са налични в Linux.",
        "Показване във файловия мениджър",
        "Този файл няма вграден преглед, който може да се покаже в Linux.",
        "Деинсталиране на приложение",
    ),
    "ca": (
        "%s no està disponible a Linux.",
        "Un gestor de fitxers modern de doble panell pensat per al teclat.",
        "AirDrop",
        "Neteja del sistema",
        "Funció no disponible",
        "Obteniu ATBCmder per a &macOS...",
        "Llicència: edició gratuïta per a Linux",
        "No s'ha trobat cap emulador de terminal en aquest sistema.",
        "No disponible a Linux",
        "Les connexions Samba encara no estan disponibles a Linux.",
        "Mostra al gestor de fitxers",
        "Aquest fitxer no té cap previsualització incrustada que es pugui mostrar a Linux.",
        "Desinstal·la l'aplicació",
    ),
    "cs": (
        "Funkce %s není v Linuxu k dispozici.",
        "Moderní dvoupanelový správce souborů ovládaný klávesnicí.",
        "AirDrop",
        "Vyčistit systém",
        "Funkce není k dispozici",
        "Získat ATBCmder pro &macOS...",
        "Licence: bezplatná edice pro Linux",
        "V tomto systému nebyl nalezen žádný emulátor terminálu.",
        "Není k dispozici v Linuxu",
        "Připojení Samba zatím nejsou v Linuxu k dispozici.",
        "Zobrazit ve správci souborů",
        "Tento soubor nemá vložený náhled, který lze v Linuxu zobrazit.",
        "Odinstalovat aplikaci",
    ),
    "da": (
        "%s er ikke tilgængelig på Linux.",
        "En moderne, tastaturorienteret filhåndtering med to paneler.",
        "AirDrop",
        "Rens system",
        "Funktion ikke tilgængelig",
        "Hent ATBCmder til &macOS...",
        "Licens: Gratis udgave til Linux",
        "Der blev ikke fundet nogen terminalemulator på dette system.",
        "Ikke tilgængelig på Linux",
        "Samba-forbindelser er endnu ikke tilgængelige på Linux.",
        "Vis i filhåndtering",
        "Denne fil har ingen indlejret forhåndsvisning, der kan vises på Linux.",
        "Afinstaller app",
    ),
    "el": (
        "Το %s δεν είναι διαθέσιμο στο Linux.",
        "Ένας σύγχρονος διαχειριστής αρχείων δύο πλαισίων, σχεδιασμένος για το πληκτρολόγιο.",
        "AirDrop",
        "Καθαρισμός συστήματος",
        "Η λειτουργία δεν είναι διαθέσιμη",
        "Αποκτήστε το ATBCmder για &macOS...",
        "Άδεια: Δωρεάν έκδοση για Linux",
        "Δεν βρέθηκε εξομοιωτής τερματικού σε αυτό το σύστημα.",
        "Μη διαθέσιμο στο Linux",
        "Οι συνδέσεις Samba δεν είναι ακόμη διαθέσιμες στο Linux.",
        "Εμφάνιση στη διαχείριση αρχείων",
        "Αυτό το αρχείο δεν έχει ενσωματωμένη προεπισκόπηση που να μπορεί να εμφανιστεί στο Linux.",
        "Απεγκατάσταση εφαρμογής",
    ),
    "hr": (
        "%s nije dostupno na Linuxu.",
        "Moderan upravitelj datoteka s dva panela, prilagođen tipkovnici.",
        "AirDrop",
        "Očisti sustav",
        "Značajka nije dostupna",
        "Preuzmi ATBCmder za &macOS...",
        "Licenca: besplatno izdanje za Linux",
        "Na ovom sustavu nije pronađen emulator terminala.",
        "Nije dostupno na Linuxu",
        "Samba veze još nisu dostupne na Linuxu.",
        "Prikaži u upravitelju datoteka",
        "Ova datoteka nema ugrađeni pregled koji se može prikazati na Linuxu.",
        "Deinstaliraj aplikaciju",
    ),
    "hu": (
        "A(z) %s nem érhető el Linuxon.",
        "Modern, billentyűzetre tervezett kétpaneles fájlkezelő.",
        "AirDrop",
        "Rendszer tisztítása",
        "A funkció nem érhető el",
        "ATBCmder beszerzése &macOS-re...",
        "Licenc: ingyenes Linux-kiadás",
        "Nem található terminálemulátor ezen a rendszeren.",
        "Linuxon nem érhető el",
        "A Samba-kapcsolatok még nem érhetők el Linuxon.",
        "Megjelenítés a fájlkezelőben",
        "Ennek a fájlnak nincs Linuxon megjeleníthető beágyazott előnézete.",
        "Alkalmazás eltávolítása",
    ),
    "nb": (
        "%s er ikke tilgjengelig på Linux.",
        "En moderne, tastaturorientert filbehandler med to paneler.",
        "AirDrop",
        "Rydd opp i systemet",
        "Funksjonen er ikke tilgjengelig",
        "Hent ATBCmder for &macOS...",
        "Lisens: Gratisutgave for Linux",
        "Fant ingen terminalemulator på dette systemet.",
        "Ikke tilgjengelig på Linux",
        "Samba-tilkoblinger er ikke tilgjengelige på Linux ennå.",
        "Vis i filbehandler",
        "Denne filen har ingen innebygd forhåndsvisning som kan vises på Linux.",
        "Avinstaller app",
    ),
    "nn": (
        "%s er ikkje tilgjengeleg på Linux.",
        "Ein moderne, tastaturorientert filhandsamar med to panel.",
        "AirDrop",
        "Rydd opp i systemet",
        "Funksjonen er ikkje tilgjengeleg",
        "Hent ATBCmder for &macOS...",
        "Lisens: Gratisutgåve for Linux",
        "Fann ingen terminalemulator på dette systemet.",
        "Ikkje tilgjengeleg på Linux",
        "Samba-tilkoplingar er ikkje tilgjengelege på Linux enno.",
        "Vis i filhandsamar",
        "Denne fila har ingen innebygd førehandsvising som kan visast på Linux.",
        "Avinstaller app",
    ),
    "nl": (
        "%s is niet beschikbaar op Linux.",
        "Een moderne bestandsbeheerder met twee panelen, gemaakt voor het toetsenbord.",
        "AirDrop",
        "Systeem opschonen",
        "Functie niet beschikbaar",
        "ATBCmder voor &macOS downloaden...",
        "Licentie: gratis editie voor Linux",
        "Er is geen terminalemulator gevonden op dit systeem.",
        "Niet beschikbaar op Linux",
        "Samba-verbindingen zijn nog niet beschikbaar op Linux.",
        "Weergeven in bestandsbeheer",
        "Dit bestand heeft geen ingesloten voorvertoning die op Linux kan worden weergegeven.",
        "App verwijderen",
    ),
    "pl": (
        "Funkcja %s nie jest dostępna w systemie Linux.",
        "Nowoczesny dwupanelowy menedżer plików do obsługi z klawiatury.",
        "AirDrop",
        "Wyczyść system",
        "Funkcja niedostępna",
        "Pobierz ATBCmder dla &macOS...",
        "Licencja: bezpłatna edycja dla systemu Linux",
        "Nie znaleziono emulatora terminala w tym systemie.",
        "Niedostępne w systemie Linux",
        "Połączenia Samba nie są jeszcze dostępne w systemie Linux.",
        "Pokaż w menedżerze plików",
        "Ten plik nie zawiera osadzonego podglądu, który można wyświetlić w systemie Linux.",
        "Odinstaluj aplikację",
    ),
    "ro": (
        "%s nu este disponibil pe Linux.",
        "Un manager de fișiere modern cu două panouri, gândit pentru tastatură.",
        "AirDrop",
        "Curățare sistem",
        "Funcție indisponibilă",
        "Obțineți ATBCmder pentru &macOS...",
        "Licență: ediție gratuită pentru Linux",
        "Nu s-a găsit niciun emulator de terminal pe acest sistem.",
        "Indisponibil pe Linux",
        "Conexiunile Samba nu sunt încă disponibile pe Linux.",
        "Afișare în managerul de fișiere",
        "Acest fișier nu are o previzualizare încorporată care să poată fi afișată pe Linux.",
        "Dezinstalare aplicație",
    ),
    "sk": (
        "Funkcia %s nie je v Linuxe k dispozícii.",
        "Moderný dvojpanelový správca súborov ovládaný klávesnicou.",
        "AirDrop",
        "Vyčistiť systém",
        "Funkcia nie je k dispozícii",
        "Získať ATBCmder pre &macOS...",
        "Licencia: bezplatná edícia pre Linux",
        "V tomto systéme sa nenašiel žiadny emulátor terminálu.",
        "Nie je k dispozícii v Linuxe",
        "Pripojenia Samba zatiaľ nie sú v Linuxe k dispozícii.",
        "Zobraziť v správcovi súborov",
        "Tento súbor nemá vložený náhľad, ktorý by sa dal v Linuxe zobraziť.",
        "Odinštalovať aplikáciu",
    ),
    "sl": (
        "%s ni na voljo v Linuxu.",
        "Sodoben dvopanelni upravitelj datotek, zasnovan za tipkovnico.",
        "AirDrop",
        "Počisti sistem",
        "Funkcija ni na voljo",
        "Prenesi ATBCmder za &macOS...",
        "Licenca: brezplačna izdaja za Linux",
        "V tem sistemu ni bilo mogoče najti emulatorja terminala.",
        "Ni na voljo v Linuxu",
        "Povezave Samba v Linuxu še niso na voljo.",
        "Pokaži v upravitelju datotek",
        "Ta datoteka nima vdelanega predogleda, ki bi ga bilo mogoče prikazati v Linuxu.",
        "Odstrani aplikacijo",
    ),
    "sr": (
        "%s није доступно на Linux-у.",
        "Модеран двопанелни менаџер датотека прилагођен тастатури.",
        "AirDrop",
        "Очисти систем",
        "Функција није доступна",
        "Преузми ATBCmder за &macOS...",
        "Лиценца: бесплатно издање за Linux",
        "На овом систему није пронађен емулатор терминала.",
        "Није доступно на Linux-у",
        "Samba везе још нису доступне на Linux-у.",
        "Прикажи у менаџеру датотека",
        "Ова датотека нема уграђени преглед који може да се прикаже на Linux-у.",
        "Деинсталирај апликацију",
    ),
    "tr": (
        "%s Linux'ta kullanılamaz.",
        "Klavye odaklı, modern, çift panelli bir dosya yöneticisi.",
        "AirDrop",
        "Sistemi Temizle",
        "Özellik Kullanılamıyor",
        "&macOS için ATBCmder'ı edinin...",
        "Lisans: Linux için Ücretsiz Sürüm",
        "Bu sistemde terminal öykünücüsü bulunamadı.",
        "Linux'ta kullanılamaz",
        "Samba bağlantıları henüz Linux'ta kullanılamıyor.",
        "Dosya Yöneticisinde Göster",
        "Bu dosyada Linux'ta gösterilebilecek gömülü bir önizleme yok.",
        "Uygulamayı Kaldır",
    ),
    "ar": (
        "%s غير متاح على Linux.",
        "مدير ملفات حديث بلوحتين مصمم للعمل بلوحة المفاتيح.",
        "AirDrop",
        "تنظيف النظام",
        "الميزة غير متاحة",
        "احصل على ATBCmder لنظام &macOS...",
        "الترخيص: الإصدار المجاني لنظام Linux",
        "لم يُعثر على محاكي طرفية في هذا النظام.",
        "غير متاح على Linux",
        "اتصالات Samba غير متاحة على Linux بعد.",
        "إظهار في مدير الملفات",
        "لا يحتوي هذا الملف على معاينة مضمّنة يمكن عرضها على Linux.",
        "إلغاء تثبيت التطبيق",
    ),
}


def _plain(menu_text: str) -> str:
    """Drop the mnemonic and trailing ellipsis from a menu label."""
    text = re.sub(r"\(&\w\)", "", menu_text).replace("&", "")
    return text.removesuffix("...").rstrip()


def _derived(language: str, text: str) -> dict[str, str]:
    """Linux wordings built from the catalog's existing macOS translations."""
    out: dict[str, str] = {}
    connections = _msgstr(text, CONNECTIONS_MACOS)
    if connections and "FTP/SFTP/Samba" in connections:
        out[CONNECTIONS_LINUX] = connections.replace("FTP/SFTP/Samba", "FTP/SFTP/WebDAV")
    tutorial = _msgstr(text, TUTORIAL_MACOS)
    old, new = CUSTOM_COLUMNS[language]
    if tutorial and tutorial.count(old) == 1 and "SMB/" in tutorial:
        out[TUTORIAL_LINUX] = tutorial.replace("SMB/", "").replace(old, new)
    return out


def _rows_with_latin_serbian() -> dict[str, tuple[str, ...]]:
    from scripts.sr_latin import to_latin

    rows = dict(ROWS)
    rows["sr@latin"] = tuple(to_latin(text) for text in ROWS["sr"])
    return rows


def messages_for(language: str, text: str) -> dict[str, str]:
    row = _rows_with_latin_serbian()[language]
    messages = dict(zip(MSGIDS, row, strict=True))
    plain = _plain(messages[GET_MACOS_MENU])
    messages[GET_MACOS_PLAIN[0]] = plain
    messages[GET_MACOS_PLAIN[1]] = plain + "..."
    messages.update(_derived(language, text))
    return messages


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    for language in _rows_with_latin_serbian():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")
        messages = messages_for(language, text)

        def fill(match: re.Match[str], messages: dict[str, str] = messages) -> str:
            msgstr = messages.get(_decode(match.group(1)))
            if msgstr is None:
                return match.group(0)
            escaped = msgstr.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            return f'msgid {match.group(1)}msgstr "{escaped}"\n'

        po_path.write_text(_ENTRY_RE.sub(fill, text), encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))


if __name__ == "__main__":
    apply()
