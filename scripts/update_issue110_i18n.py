#!/usr/bin/env python3
"""Add issue #110 conflict-safety strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "Cannot overwrite directory '%s': it overlaps the source '%s'",
    "Cannot replace directory '%s' with a symbolic link",
    "Symbolic link cycle detected, skipping '%s'",
    "Cannot rename existing target '%s': %s",
]

TRANSLATIONS: dict[str, tuple[str, str, str, str]] = {
    "ar": ("لا يمكن الكتابة فوق المجلد '%s': يتداخل مع المصدر '%s'", "لا يمكن استبدال المجلد '%s' بارتباط رمزي", "تم اكتشاف حلقة في الارتباطات الرمزية، تخطي '%s'", "لا يمكن إعادة تسمية الهدف الموجود '%s': %s"),
    "be": ("Немагчыма перазапісаць папку '%s': яна перасякаецца з крыніцай '%s'", "Немагчыма замяніць папку '%s' сімвалічнай спасылкай", "Выяўлены цыкл сімвалічных спасылак, '%s' прапушчана", "Немагчыма перайменаваць існуючую мэту '%s': %s"),
    "bg": ("Папката '%s' не може да бъде презаписана: припокрива източника '%s'", "Папката '%s' не може да бъде заменена със символна връзка", "Открит е цикъл от символни връзки, '%s' се пропуска", "Съществуващата цел '%s' не може да бъде преименувана: %s"),
    "ca": ("No es pot sobreescriure la carpeta '%s': se superposa amb l'origen '%s'", "No es pot substituir la carpeta '%s' per un enllaç simbòlic", "S'ha detectat un cicle d'enllaços simbòlics; s'omet '%s'", "No es pot canviar el nom de la destinació existent '%s': %s"),
    "cs": ("Složku '%s' nelze přepsat: překrývá se se zdrojem '%s'", "Složku '%s' nelze nahradit symbolickým odkazem", "Zjištěna smyčka symbolických odkazů, '%s' přeskočeno", "Existující cíl '%s' nelze přejmenovat: %s"),
    "da": ("Mappen '%s' kan ikke overskrives: den overlapper kilden '%s'", "Mappen '%s' kan ikke erstattes af et symbolsk link", "Cyklus i symbolske links fundet, springer '%s' over", "Det eksisterende mål '%s' kan ikke omdøbes: %s"),
    "de": ("Ordner '%s' kann nicht überschrieben werden: Er überschneidet sich mit der Quelle '%s'", "Ordner '%s' kann nicht durch einen symbolischen Link ersetzt werden", "Zyklus bei symbolischen Links erkannt, '%s' wird übersprungen", "Vorhandenes Ziel '%s' kann nicht umbenannt werden: %s"),
    "el": ("Δεν είναι δυνατή η αντικατάσταση του φακέλου '%s': επικαλύπτεται με την πηγή '%s'", "Δεν είναι δυνατή η αντικατάσταση του φακέλου '%s' με συμβολικό σύνδεσμο", "Εντοπίστηκε κύκλος συμβολικών συνδέσμων, παράλειψη του '%s'", "Δεν είναι δυνατή η μετονομασία του υπάρχοντος προορισμού '%s': %s"),
    "es": ("No se puede sobrescribir la carpeta '%s': se solapa con el origen '%s'", "No se puede reemplazar la carpeta '%s' por un enlace simbólico", "Se detectó un ciclo de enlaces simbólicos; se omite '%s'", "No se puede renombrar el destino existente '%s': %s"),
    "fr": ("Impossible d'écraser le dossier '%s' : il chevauche la source '%s'", "Impossible de remplacer le dossier '%s' par un lien symbolique", "Cycle de liens symboliques détecté, '%s' ignoré", "Impossible de renommer la cible existante '%s' : %s"),
    "hr": ("Mapu '%s' nije moguće prepisati: preklapa se s izvorom '%s'", "Mapu '%s' nije moguće zamijeniti simboličkom vezom", "Otkriven je ciklus simboličkih veza, preskače se '%s'", "Postojeće odredište '%s' nije moguće preimenovati: %s"),
    "hu": ("A(z) '%s' mappa nem írható felül: átfedésben van a(z) '%s' forrással", "A(z) '%s' mappa nem cserélhető le szimbolikus hivatkozásra", "Szimbolikus hivatkozási ciklus észlelve, '%s' kihagyva", "A meglévő '%s' célt nem lehet átnevezni: %s"),
    "it": ("Impossibile sovrascrivere la cartella '%s': si sovrappone all'origine '%s'", "Impossibile sostituire la cartella '%s' con un collegamento simbolico", "Rilevato un ciclo di collegamenti simbolici, '%s' ignorato", "Impossibile rinominare la destinazione esistente '%s': %s"),
    "ja": ("フォルダー '%s' を上書きできません: コピー元 '%s' と重なっています", "フォルダー '%s' をシンボリックリンクで置き換えることはできません", "シンボリックリンクの循環を検出したため '%s' をスキップします", "既存の宛先 '%s' の名前を変更できません: %s"),
    "ko": ("폴더 '%s'을(를) 덮어쓸 수 없습니다: 원본 '%s'과(와) 겹칩니다", "폴더 '%s'을(를) 심볼릭 링크로 바꿀 수 없습니다", "심볼릭 링크 순환이 감지되어 '%s'을(를) 건너뜁니다", "기존 대상 '%s'의 이름을 바꿀 수 없습니다: %s"),
    "nb": ("Mappen '%s' kan ikke overskrives: den overlapper kilden '%s'", "Mappen '%s' kan ikke erstattes med en symbolsk lenke", "Syklus i symbolske lenker oppdaget, hopper over '%s'", "Det eksisterende målet '%s' kan ikke gis nytt navn: %s"),
    "nl": ("Map '%s' kan niet worden overschreven: deze overlapt met de bron '%s'", "Map '%s' kan niet worden vervangen door een symbolische koppeling", "Cyclus in symbolische koppelingen gedetecteerd, '%s' wordt overgeslagen", "Bestaand doel '%s' kan niet worden hernoemd: %s"),
    "nn": ("Mappa '%s' kan ikkje overskrivast: ho overlappar kjelda '%s'", "Mappa '%s' kan ikkje erstattast med ei symbolsk lenkje", "Syklus i symbolske lenkjer oppdaga, hoppar over '%s'", "Det eksisterande målet '%s' kan ikkje få nytt namn: %s"),
    "pl": ("Nie można nadpisać folderu '%s': pokrywa się ze źródłem '%s'", "Nie można zastąpić folderu '%s' dowiązaniem symbolicznym", "Wykryto cykl dowiązań symbolicznych, pomijanie '%s'", "Nie można zmienić nazwy istniejącego celu '%s': %s"),
    "pt": ("Não é possível substituir a pasta '%s': sobrepõe-se à origem '%s'", "Não é possível substituir a pasta '%s' por uma ligação simbólica", "Ciclo de ligações simbólicas detetado; '%s' ignorado", "Não é possível mudar o nome do destino existente '%s': %s"),
    "pt_BR": ("Não é possível sobrescrever a pasta '%s': ela se sobrepõe à origem '%s'", "Não é possível substituir a pasta '%s' por um link simbólico", "Ciclo de links simbólicos detectado; '%s' ignorado", "Não é possível renomear o destino existente '%s': %s"),
    "ro": ("Folderul '%s' nu poate fi suprascris: se suprapune cu sursa '%s'", "Folderul '%s' nu poate fi înlocuit cu o legătură simbolică", "Ciclu de legături simbolice detectat, '%s' este omis", "Ținta existentă '%s' nu poate fi redenumită: %s"),
    "ru": ("Невозможно перезаписать папку '%s': она пересекается с источником '%s'", "Невозможно заменить папку '%s' символической ссылкой", "Обнаружен цикл символических ссылок, '%s' пропущено", "Невозможно переименовать существующий объект '%s': %s"),
    "sk": ("Priečinok '%s' nemožno prepísať: prekrýva sa so zdrojom '%s'", "Priečinok '%s' nemožno nahradiť symbolickým odkazom", "Zistená slučka symbolických odkazov, '%s' sa preskakuje", "Existujúci cieľ '%s' nemožno premenovať: %s"),
    "sl": ("Mape '%s' ni mogoče prepisati: prekriva se z virom '%s'", "Mape '%s' ni mogoče nadomestiti s simbolno povezavo", "Zaznan je cikel simbolnih povezav, '%s' je preskočen", "Obstoječega cilja '%s' ni mogoče preimenovati: %s"),
    "sr": ("Фасцикла '%s' не може да се препише: преклапа се са извором '%s'", "Фасцикла '%s' не може да се замени симболичком везом", "Откривен је циклус симболичких веза, '%s' се прескаче", "Постојеће одредиште '%s' не може да се преименује: %s"),
    "sr@latin": ("Fascikla '%s' ne može da se prepiše: preklapa se sa izvorom '%s'", "Fascikla '%s' ne može da se zameni simboličkom vezom", "Otkriven je ciklus simboličkih veza, '%s' se preskače", "Postojeće odredište '%s' ne može da se preimenuje: %s"),
    "tr": ("'%s' klasörünün üzerine yazılamaz: kaynak '%s' ile çakışıyor", "'%s' klasörü sembolik bağlantıyla değiştirilemez", "Sembolik bağlantı döngüsü algılandı, '%s' atlanıyor", "Mevcut hedef '%s' yeniden adlandırılamıyor: %s"),
    "uk": ("Неможливо перезаписати теку '%s': вона перетинається з джерелом '%s'", "Неможливо замінити теку '%s' символічним посиланням", "Виявлено цикл символічних посилань, '%s' пропущено", "Неможливо перейменувати наявний об'єкт '%s': %s"),
    "zh_CN": ("无法覆盖目录“%s”：它与源“%s”重叠", "无法用符号链接替换目录“%s”", "检测到符号链接循环，已跳过“%s”", "无法重命名已有目标“%s”：%s"),
    "zh_TW": ("無法覆寫目錄「%s」：它與來源「%s」重疊", "無法以符號連結取代目錄「%s」", "偵測到符號連結循環，已略過「%s」", "無法重新命名既有目標「%s」：%s"),
}

REF = "#: src/atbcmder/core/file_ops.py"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _append_missing(path: Path, pairs: list[tuple[str, str]]) -> int:
    content = path.read_text(encoding="utf-8")
    added = 0
    for msgid, msgstr in pairs:
        if f'msgid "{_esc(msgid)}"' in content:
            continue
        content = content.rstrip("\n") + f'\n\n{REF}\nmsgid "{_esc(msgid)}"\nmsgstr "{_esc(msgstr)}"\n'
        added += 1
    path.write_text(content, encoding="utf-8")
    return added


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    print(f"[pot     ] added {_append_missing(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _append_missing(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] added {n}, compiled {count}")


if __name__ == "__main__":
    main()
