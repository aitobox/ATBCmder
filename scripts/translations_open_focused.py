"""Curated 'open focused item in opposite panel' translations (issue #261) for every catalog.

Run ``python -m scripts.translations_open_focused`` to write these msgstrs into each
``.po`` file and recompile the ``.mo`` catalogs.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

MESSAGES = (
    "Open the focused folder or archive in the opposite panel",
    "{keys} opens the folder or archive under the cursor in the other panel "
    "(\"..\" opens the parent folder). When off, the other panel just switches to the current folder.",
)

_ROWS = {
    "zh_CN": "在对面面板中打开光标所在的文件夹或压缩包|{keys} 会在另一侧面板中打开光标所在的文件夹或压缩包（选中“..”则打开上级文件夹）。关闭时，另一侧面板仅切换到当前文件夹。",
    "zh_TW": "在對面面板中開啟游標所在的資料夾或壓縮檔|{keys} 會在另一側面板中開啟游標所在的資料夾或壓縮檔（選取「..」則開啟上層資料夾）。關閉時，另一側面板僅切換到目前的資料夾。",
    "ja": "カーソル位置のフォルダーまたはアーカイブを反対側のパネルで開く|{keys} でカーソル位置のフォルダーまたはアーカイブをもう一方のパネルで開きます（「..」では親フォルダーを開きます）。オフの場合、もう一方のパネルは現在のフォルダーに切り替わるだけです。",
    "ko": "커서가 있는 폴더나 압축 파일을 반대쪽 패널에서 열기|{keys} 키로 커서가 있는 폴더나 압축 파일을 다른 패널에서 엽니다(\"..\"는 상위 폴더를 엽니다). 끄면 다른 패널이 현재 폴더로만 전환됩니다.",
    "de": "Fokussierten Ordner oder fokussiertes Archiv im gegenüberliegenden Panel öffnen|{keys} öffnet den Ordner oder das Archiv unter dem Cursor im anderen Panel („..“ öffnet den übergeordneten Ordner). Ist die Option aus, wechselt das andere Panel nur in den aktuellen Ordner.",
    "fr": "Ouvrir le dossier ou l'archive sélectionné dans le panneau opposé|{keys} ouvre le dossier ou l'archive sous le curseur dans l'autre panneau (« .. » ouvre le dossier parent). Désactivé, l'autre panneau affiche simplement le dossier courant.",
    "es": "Abrir la carpeta o el archivo comprimido enfocado en el panel opuesto|{keys} abre la carpeta o el archivo comprimido bajo el cursor en el otro panel (\"..\" abre la carpeta superior). Si está desactivado, el otro panel solo cambia a la carpeta actual.",
    "it": "Apri la cartella o l'archivio selezionato nel pannello opposto|{keys} apre la cartella o l'archivio sotto il cursore nell'altro pannello (\"..\" apre la cartella superiore). Se disattivato, l'altro pannello passa semplicemente alla cartella corrente.",
    "pt": "Abrir a pasta ou o arquivo comprimido em foco no painel oposto|{keys} abre a pasta ou o arquivo comprimido sob o cursor no outro painel (\"..\" abre a pasta superior). Se estiver desativado, o outro painel apenas muda para a pasta atual.",
    "pt_BR": "Abrir a pasta ou o arquivo compactado em foco no painel oposto|{keys} abre a pasta ou o arquivo compactado sob o cursor no outro painel (\"..\" abre a pasta pai). Quando desativado, o outro painel apenas muda para a pasta atual.",
    "ru": "Открывать папку или архив под курсором на противоположной панели|{keys} открывает папку или архив под курсором на другой панели («..» открывает родительскую папку). Если выключено, другая панель просто переходит в текущую папку.",
    "uk": "Відкривати теку або архів під курсором на протилежній панелі|{keys} відкриває теку або архів під курсором на іншій панелі («..» відкриває батьківську теку). Якщо вимкнено, інша панель просто переходить до поточної теки.",
    "be": "Адкрываць тэчку або архіў пад курсорам на супрацьлеглай панэлі|{keys} адкрывае тэчку або архіў пад курсорам на іншай панэлі («..» адкрывае бацькоўскую тэчку). Калі выключана, іншая панэль проста пераходзіць у бягучую тэчку.",
    "bg": "Отваряне на папката или архива под курсора в отсрещния панел|{keys} отваря папката или архива под курсора в другия панел („..“ отваря родителската папка). Когато е изключено, другият панел просто преминава към текущата папка.",
    "ca": "Obre la carpeta o l'arxiu enfocat al plafó oposat|{keys} obre la carpeta o l'arxiu sota el cursor a l'altre plafó («..» obre la carpeta superior). Si està desactivat, l'altre plafó només canvia a la carpeta actual.",
    "cs": "Otevřít složku nebo archiv pod kurzorem v protějším panelu|{keys} otevře složku nebo archiv pod kurzorem v druhém panelu („..“ otevře nadřazenou složku). Když je volba vypnutá, druhý panel jen přejde do aktuální složky.",
    "sk": "Otvoriť priečinok alebo archív pod kurzorom v protiľahlom paneli|{keys} otvorí priečinok alebo archív pod kurzorom v druhom paneli („..“ otvorí nadradený priečinok). Keď je voľba vypnutá, druhý panel len prejde do aktuálneho priečinka.",
    "pl": "Otwieraj folder lub archiwum pod kursorem w przeciwległym panelu|{keys} otwiera folder lub archiwum pod kursorem w drugim panelu („..” otwiera folder nadrzędny). Gdy opcja jest wyłączona, drugi panel po prostu przechodzi do bieżącego folderu.",
    "sl": "Odpri mapo ali arhiv pod kazalcem v nasprotni plošči|{keys} odpre mapo ali arhiv pod kazalcem v drugi plošči (»..« odpre nadrejeno mapo). Ko je možnost izklopljena, druga plošča le preklopi na trenutno mapo.",
    "hr": "Otvori mapu ili arhivu pod kursorom u suprotnom panelu|{keys} otvara mapu ili arhivu pod kursorom u drugom panelu („..” otvara nadređenu mapu). Kad je isključeno, drugi panel samo prelazi u trenutnu mapu.",
    "sr": "Отвори фасциклу или архиву под курсором у супротном панелу|{keys} отвара фасциклу или архиву под курсором у другом панелу („..” отвара надређену фасциклу). Када је искључено, други панел само прелази у тренутну фасциклу.",
    "sr@latin": "Otvori fasciklu ili arhivu pod kursorom u suprotnom panelu|{keys} otvara fasciklu ili arhivu pod kursorom u drugom panelu („..” otvara nadređenu fasciklu). Kada je isključeno, drugi panel samo prelazi u trenutnu fasciklu.",
    "hu": "A kurzor alatti mappa vagy archívum megnyitása a szemközti panelen|A(z) {keys} a kurzor alatti mappát vagy archívumot a másik panelen nyitja meg (a „..” a szülőmappát nyitja meg). Kikapcsolva a másik panel csak az aktuális mappára vált.",
    "ro": "Deschide dosarul sau arhiva de sub cursor în panoul opus|{keys} deschide dosarul sau arhiva de sub cursor în celălalt panou („..” deschide dosarul părinte). Când opțiunea este dezactivată, celălalt panou doar trece la dosarul curent.",
    "el": "Άνοιγμα του φακέλου ή του αρχείου συμπίεσης υπό τον κέρσορα στο απέναντι πλαίσιο|Το {keys} ανοίγει τον φάκελο ή το αρχείο συμπίεσης υπό τον κέρσορα στο άλλο πλαίσιο (το «..» ανοίγει τον γονικό φάκελο). Όταν είναι ανενεργό, το άλλο πλαίσιο απλώς μεταβαίνει στον τρέχοντα φάκελο.",
    "tr": "İmleçteki klasörü veya arşivi karşı panelde aç|{keys}, imleçteki klasörü veya arşivi diğer panelde açar (\"..\" üst klasörü açar). Kapalıyken diğer panel yalnızca geçerli klasöre geçer.",
    "nl": "Map of archief onder de cursor openen in het tegenoverliggende paneel|{keys} opent de map of het archief onder de cursor in het andere paneel (\"..\" opent de bovenliggende map). Als dit uit staat, schakelt het andere paneel alleen naar de huidige map.",
    "da": "Åbn mappen eller arkivet under markøren i det modsatte panel|{keys} åbner mappen eller arkivet under markøren i det andet panel (\"..\" åbner den overordnede mappe). Når indstillingen er slået fra, skifter det andet panel blot til den aktuelle mappe.",
    "nb": "Åpne mappen eller arkivet under markøren i motsatt panel|{keys} åpner mappen eller arkivet under markøren i det andre panelet («..» åpner overordnet mappe). Når innstillingen er av, bytter det andre panelet bare til gjeldende mappe.",
    "nn": "Opne mappa eller arkivet under markøren i motsett panel|{keys} opnar mappa eller arkivet under markøren i det andre panelet («..» opnar overordna mappe). Når innstillinga er av, byter det andre panelet berre til gjeldande mappe.",
    "ar": "فتح المجلد أو الأرشيف المحدد في اللوحة المقابلة|يفتح {keys} المجلد أو الأرشيف الموجود تحت المؤشر في اللوحة الأخرى (يفتح \"..\" المجلد الأصل). عند إيقاف الخيار، تنتقل اللوحة الأخرى إلى المجلد الحالي فقط.",
}

TRANSLATIONS: dict[str, dict[str, str]] = {
    language: dict(zip(MESSAGES, row.split("|"), strict=True))
    for language, row in _ROWS.items()
}

# msgid (single or wrapped) followed by an empty msgstr.
_ENTRY_RE = re.compile(r'^msgid ((?:".*"\n)+)msgstr ""\n', re.MULTILINE)


def _decode(lines: str) -> str:
    return "".join(ast.literal_eval(line) for line in lines.splitlines())


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    for language, messages in TRANSLATIONS.items():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")

        def fill(match: re.Match[str], messages: dict[str, str] = messages) -> str:
            msgstr = messages.get(_decode(match.group(1)))
            if msgstr is None:
                return match.group(0)
            escaped = msgstr.replace("\\", "\\\\").replace('"', '\\"')
            return f'msgid {match.group(1)}msgstr "{escaped}"\n'

        po_path.write_text(_ENTRY_RE.sub(fill, text), encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))


if __name__ == "__main__":
    apply()
