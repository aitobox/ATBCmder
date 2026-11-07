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
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["جارٍ التحميل…", "جارٍ الاتصال بالخادم البعيد"],
    "be": ["Загрузка…", "Падключэнне да аддаленага сервера"],
    "bg": ["Зареждане…", "Свързване с отдалечения сървър"],
    "ca": ["S'està carregant…", "S'està connectant al servidor remot"],
    "cs": ["Načítání…", "Připojování ke vzdálenému serveru"],
    "da": ["Indlæser…", "Opretter forbindelse til fjernserver"],
    "de": ["Wird geladen…", "Verbindung zum Remote-Server wird hergestellt"],
    "el": ["Φόρτωση…", "Σύνδεση με τον απομακρυσμένο διακομιστή"],
    "es": ["Cargando…", "Conectando con el servidor remoto"],
    "fr": ["Chargement…", "Connexion au serveur distant"],
    "hr": ["Učitavanje…", "Povezivanje s udaljenim poslužiteljem"],
    "hu": ["Betöltés…", "Csatlakozás a távoli kiszolgálóhoz"],
    "it": ["Caricamento…", "Connessione al server remoto"],
    "ja": ["読み込み中…", "リモートサーバーに接続中"],
    "ko": ["불러오는 중…", "원격 서버에 연결하는 중"],
    "nb": ["Laster inn…", "Kobler til ekstern server"],
    "nl": ["Laden…", "Verbinding maken met externe server"],
    "nn": ["Lastar inn…", "Koplar til ekstern tenar"],
    "pl": ["Wczytywanie…", "Łączenie z serwerem zdalnym"],
    "pt": ["A carregar…", "A ligar ao servidor remoto"],
    "pt_BR": ["Carregando…", "Conectando ao servidor remoto"],
    "ro": ["Se încarcă…", "Conectare la serverul la distanță"],
    "ru": ["Загрузка…", "Подключение к удалённому серверу"],
    "sk": ["Načítava sa…", "Pripája sa k vzdialenému serveru"],
    "sl": ["Nalaganje …", "Povezovanje z oddaljenim strežnikom"],
    "sr": ["Учитавање…", "Повезивање са удаљеним сервером"],
    "sr@latin": ["Učitavanje…", "Povezivanje sa udaljenim serverom"],
    "tr": ["Yükleniyor…", "Uzak sunucuya bağlanılıyor"],
    "uk": ["Завантаження…", "Підключення до віддаленого сервера"],
    "zh_CN": ["正在加载…", "正在连接远程服务器"],
    "zh_TW": ["正在載入…", "正在連線遠端伺服器"],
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
