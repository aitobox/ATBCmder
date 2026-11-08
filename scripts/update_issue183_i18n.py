#!/usr/bin/env python3
"""Add issue #183 terminal pre-fill strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

# (source reference, msgid) in the order used by TRANSLATIONS below.
IDS = [
    ("#: src/atbcmder/ui/main_window_navigation.py", "Command placed in Terminal. Press Return to run it."),
    ("#: src/atbcmder/platform/terminal.py", "Press Up Arrow, then Return, to run the command."),
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["تمت كتابة الأمر في الطرفية. اضغط Return لتنفيذه.", "اضغط السهم لأعلى ثم Return لتنفيذ الأمر."],
    "be": ["Каманда ўстаўлена ў тэрмінал. Націсніце Return, каб выканаць яе.", "Націсніце стрэлку ўверх, потым Return, каб выканаць каманду."],
    "bg": ["Командата е въведена в терминала. Натиснете Return, за да я изпълните.", "Натиснете стрелка нагоре, след това Return, за да изпълните командата."],
    "ca": ["L'ordre s'ha escrit al terminal. Premeu Retorn per executar-la.", "Premeu la fletxa amunt i després Retorn per executar l'ordre."],
    "cs": ["Příkaz je vložen v terminálu. Spusťte ho klávesou Return.", "Stiskněte šipku nahoru a pak Return pro spuštění příkazu."],
    "da": ["Kommandoen er skrevet i terminalen. Tryk på Retur for at køre den.", "Tryk på pil op og derefter Retur for at køre kommandoen."],
    "de": ["Befehl im Terminal eingetragen. Zum Ausführen Return drücken.", "Pfeil nach oben und dann Return drücken, um den Befehl auszuführen."],
    "el": ["Η εντολή γράφτηκε στο τερματικό. Πατήστε Return για να εκτελεστεί.", "Πατήστε το πάνω βέλος και μετά Return για να εκτελέσετε την εντολή."],
    "es": ["Orden escrita en el terminal. Pulse Intro para ejecutarla.", "Pulse la flecha arriba y luego Intro para ejecutar la orden."],
    "fr": ["Commande saisie dans le Terminal. Appuyez sur Retour pour l'exécuter.", "Appuyez sur Flèche haut, puis sur Retour, pour exécuter la commande."],
    "hr": ["Naredba je upisana u terminal. Pritisnite Return za izvršavanje.", "Pritisnite strelicu gore, zatim Return za izvršavanje naredbe."],
    "hu": ["A parancs bekerült a terminálba. Futtatásához nyomja meg a Return billentyűt.", "Nyomja meg a fel nyilat, majd a Return billentyűt a parancs futtatásához."],
    "it": ["Comando inserito nel Terminale. Premi Invio per eseguirlo.", "Premi Freccia su e poi Invio per eseguire il comando."],
    "ja": ["コマンドをターミナルに入力しました。Return キーで実行します。", "上矢印キーを押してから Return キーで実行します。"],
    "ko": ["터미널에 명령을 입력해 두었습니다. Return 키를 눌러 실행하세요.", "위쪽 화살표를 누른 다음 Return 키를 눌러 명령을 실행하세요."],
    "nb": ["Kommandoen er skrevet inn i terminalen. Trykk Retur for å kjøre den.", "Trykk pil opp og deretter Retur for å kjøre kommandoen."],
    "nl": ["Opdracht staat klaar in Terminal. Druk op Return om hem uit te voeren.", "Druk op pijl-omhoog en dan op Return om de opdracht uit te voeren."],
    "nn": ["Kommandoen er skriven inn i terminalen. Trykk Retur for å køyre han.", "Trykk pil opp og deretter Retur for å køyre kommandoen."],
    "pl": ["Polecenie wpisano w terminalu. Naciśnij Return, aby je wykonać.", "Naciśnij strzałkę w górę, a potem Return, aby wykonać polecenie."],
    "pt": ["Comando escrito no Terminal. Prima Return para o executar.", "Prima a seta para cima e depois Return para executar o comando."],
    "pt_BR": ["Comando digitado no Terminal. Pressione Return para executá-lo.", "Pressione a seta para cima e depois Return para executar o comando."],
    "ro": ["Comanda a fost scrisă în terminal. Apăsați Return pentru a o rula.", "Apăsați săgeata sus, apoi Return, pentru a rula comanda."],
    "ru": ["Команда вставлена в терминал. Нажмите Return, чтобы выполнить её.", "Нажмите стрелку вверх, затем Return, чтобы выполнить команду."],
    "sk": ["Príkaz je vložený v termináli. Spustite ho klávesom Return.", "Stlačte šípku nahor a potom Return na spustenie príkazu."],
    "sl": ["Ukaz je vpisan v terminal. Pritisnite Return, da ga zaženete.", "Pritisnite puščico gor in nato Return, da zaženete ukaz."],
    "sr": ["Наредба је уписана у терминал. Притисните Return да је извршите.", "Притисните стрелицу нагоре, па Return да извршите наредбу."],
    "sr@latin": ["Naredba je upisana u terminal. Pritisnite Return da je izvršite.", "Pritisnite strelicu nagore, pa Return da izvršite naredbu."],
    "tr": ["Komut Terminal'e yazıldı. Çalıştırmak için Return tuşuna basın.", "Komutu çalıştırmak için Yukarı Ok'a, ardından Return tuşuna basın."],
    "uk": ["Команду вставлено в термінал. Натисніть Return, щоб виконати її.", "Натисніть стрілку вгору, потім Return, щоб виконати команду."],
    "zh_CN": ["命令已填入终端，请按回车键确认执行。", "请按上方向键，再按回车键执行该命令。"],
    "zh_TW": ["指令已填入終端機，請按 Return 鍵確認執行。", "請按向上鍵，再按 Return 鍵執行該指令。"],
}


def _upsert(path: Path, strs: list[str]) -> int:
    changed = 0
    for (ref, msgid), msgstr in zip(IDS, strs):
        base.REF = ref  # reuse the upsert helper with each string's source reference
        changed += base._upsert(path, [(msgid, msgstr)])
    return changed


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
    print(f"[pot     ] added {_upsert(locale_dir / 'atbcmder.pot', [''] * len(IDS))}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _upsert(po_path, strs)
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
