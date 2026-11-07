#!/usr/bin/env python3
"""Add issue #127 UI-thread-blocking strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/breadcrumb_bar.py src/atbcmder/ui/main_window.py"

IDS = [
    "Loading…",
    "Connecting to Remote Server",
    "Connection Error",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["جارٍ التحميل…", "جارٍ الاتصال بالخادم البعيد", "خطأ في الاتصال"],
    "be": ["Загрузка…", "Падключэнне да аддаленага сервера", "Памылка злучэння"],
    "bg": ["Зареждане…", "Свързване с отдалечения сървър", "Грешка при свързване"],
    "ca": ["S'està carregant…", "S'està connectant al servidor remot", "Error de connexió"],
    "cs": ["Načítání…", "Připojování ke vzdálenému serveru", "Chyba připojení"],
    "da": ["Indlæser…", "Opretter forbindelse til fjernserver", "Forbindelsesfejl"],
    "de": ["Wird geladen…", "Verbindung zum Remote-Server wird hergestellt", "Verbindungsfehler"],
    "el": ["Φόρτωση…", "Σύνδεση με τον απομακρυσμένο διακομιστή", "Σφάλμα σύνδεσης"],
    "es": ["Cargando…", "Conectando con el servidor remoto", "Error de conexión"],
    "fr": ["Chargement…", "Connexion au serveur distant", "Erreur de connexion"],
    "hr": ["Učitavanje…", "Povezivanje s udaljenim poslužiteljem", "Pogreška povezivanja"],
    "hu": ["Betöltés…", "Csatlakozás a távoli kiszolgálóhoz", "Kapcsolódási hiba"],
    "it": ["Caricamento…", "Connessione al server remoto", "Errore di connessione"],
    "ja": ["読み込み中…", "リモートサーバーに接続中", "接続エラー"],
    "ko": ["불러오는 중…", "원격 서버에 연결하는 중", "연결 오류"],
    "nb": ["Laster inn…", "Kobler til ekstern server", "Tilkoblingsfeil"],
    "nl": ["Laden…", "Verbinding maken met externe server", "Verbindingsfout"],
    "nn": ["Lastar inn…", "Koplar til ekstern tenar", "Tilkoplingsfeil"],
    "pl": ["Wczytywanie…", "Łączenie z serwerem zdalnym", "Błąd połączenia"],
    "pt": ["A carregar…", "A ligar ao servidor remoto", "Erro de ligação"],
    "pt_BR": ["Carregando…", "Conectando ao servidor remoto", "Erro de conexão"],
    "ro": ["Se încarcă…", "Conectare la serverul la distanță", "Eroare de conexiune"],
    "ru": ["Загрузка…", "Подключение к удалённому серверу", "Ошибка подключения"],
    "sk": ["Načítava sa…", "Pripája sa k vzdialenému serveru", "Chyba pripojenia"],
    "sl": ["Nalaganje …", "Povezovanje z oddaljenim strežnikom", "Napaka povezave"],
    "sr": ["Учитавање…", "Повезивање са удаљеним сервером", "Грешка при повезивању"],
    "sr@latin": ["Učitavanje…", "Povezivanje sa udaljenim serverom", "Greška pri povezivanju"],
    "tr": ["Yükleniyor…", "Uzak sunucuya bağlanılıyor", "Bağlantı Hatası"],
    "uk": ["Завантаження…", "Підключення до віддаленого сервера", "Помилка підключення"],
    "zh_CN": ["正在加载…", "正在连接远程服务器", "连接错误"],
    "zh_TW": ["正在載入…", "正在連線遠端伺服器", "連線錯誤"],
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
