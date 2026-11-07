#!/usr/bin/env python3
"""Add issue #161 transfer-engine safety strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/vfs/network_transfer.py"

IDS = [
    "Cannot overwrite directory '%s' with non-directory '%s'",
    "Cannot move '%s' onto itself",
    "Cannot replace '%s': the existing file could not be removed",
    "The new copy was uploaded as '%s' but could not be renamed to '%s'",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": [
        "لا يمكن استبدال المجلد '%s' بالعنصر '%s' لأنه ليس مجلدًا",
        "لا يمكن نقل '%s' إلى نفسه",
        "تعذّر استبدال '%s': لم يمكن حذف الملف الموجود",
        "رُفعت النسخة الجديدة باسم '%s' لكن تعذّرت إعادة تسميتها إلى '%s'",
    ],
    "be": [
        "Немагчыма замяніць тэчку «%s» элементам «%s», які не з'яўляецца тэчкай",
        "Немагчыма перамясціць «%s» у самога сябе",
        "Немагчыма замяніць «%s»: не ўдалося выдаліць існы файл",
        "Новая копія запампавана як «%s», але не ўдалося перайменаваць яе ў «%s»",
    ],
    "bg": [
        "Папката „%s“ не може да бъде заменена с „%s“, който не е папка",
        "„%s“ не може да бъде преместен върху самия себе си",
        "„%s“ не може да бъде заменен: съществуващият файл не може да бъде изтрит",
        "Новото копие е качено като „%s“, но не може да бъде преименувано на „%s“",
    ],
    "ca": [
        "No es pot sobreescriure la carpeta «%s» amb «%s», que no és una carpeta",
        "No es pot moure «%s» sobre si mateix",
        "No es pot substituir «%s»: no s'ha pogut eliminar el fitxer existent",
        "La còpia nova s'ha pujat com a «%s», però no s'ha pogut canviar el nom a «%s»",
    ],
    "cs": [
        "Složku „%s“ nelze přepsat položkou „%s“, která není složkou",
        "„%s“ nelze přesunout sám na sebe",
        "„%s“ nelze nahradit: stávající soubor se nepodařilo odstranit",
        "Nová kopie byla nahrána jako „%s“, ale nepodařilo se ji přejmenovat na „%s“",
    ],
    "da": [
        "Mappen \"%s\" kan ikke overskrives med \"%s\", som ikke er en mappe",
        "\"%s\" kan ikke flyttes oven i sig selv",
        "\"%s\" kan ikke erstattes: den eksisterende fil kunne ikke fjernes",
        "Den nye kopi blev uploadet som \"%s\", men kunne ikke omdøbes til \"%s\"",
    ],
    "de": [
        "Der Ordner „%s“ kann nicht durch „%s“ ersetzt werden, da dies kein Ordner ist",
        "„%s“ kann nicht auf sich selbst verschoben werden",
        "„%s“ kann nicht ersetzt werden: Die vorhandene Datei konnte nicht entfernt werden",
        "Die neue Kopie wurde als „%s“ hochgeladen, konnte aber nicht in „%s“ umbenannt werden",
    ],
    "el": [
        "Δεν είναι δυνατή η αντικατάσταση του φακέλου «%s» με το «%s», που δεν είναι φάκελος",
        "Δεν είναι δυνατή η μετακίνηση του «%s» πάνω στον εαυτό του",
        "Δεν είναι δυνατή η αντικατάσταση του «%s»: το υπάρχον αρχείο δεν μπόρεσε να αφαιρεθεί",
        "Το νέο αντίγραφο ανέβηκε ως «%s», αλλά δεν ήταν δυνατή η μετονομασία του σε «%s»",
    ],
    "es": [
        "No se puede sobrescribir la carpeta «%s» con «%s», que no es una carpeta",
        "No se puede mover «%s» sobre sí mismo",
        "No se puede reemplazar «%s»: no se pudo eliminar el archivo existente",
        "La nueva copia se subió como «%s», pero no se pudo cambiar su nombre a «%s»",
    ],
    "fr": [
        "Impossible de remplacer le dossier « %s » par « %s », qui n'est pas un dossier",
        "Impossible de déplacer « %s » sur lui-même",
        "Impossible de remplacer « %s » : le fichier existant n'a pas pu être supprimé",
        "La nouvelle copie a été envoyée sous le nom « %s », mais n'a pas pu être renommée en « %s »",
    ],
    "hr": [
        "Mapu „%s” nije moguće prebrisati stavkom „%s”, koja nije mapa",
        "„%s” nije moguće premjestiti na samu sebe",
        "„%s” nije moguće zamijeniti: postojeću datoteku nije bilo moguće ukloniti",
        "Nova kopija prenesena je kao „%s”, ali je nije bilo moguće preimenovati u „%s”",
    ],
    "hu": [
        "A(z) „%s” mappa nem írható felül a(z) „%s” elemmel, mert az nem mappa",
        "A(z) „%s” nem helyezhető át önmagára",
        "A(z) „%s” nem cserélhető le: a meglévő fájlt nem sikerült eltávolítani",
        "Az új másolat „%s” néven feltöltődött, de nem sikerült átnevezni erre: „%s”",
    ],
    "it": [
        "Impossibile sovrascrivere la cartella «%s» con «%s», che non è una cartella",
        "Impossibile spostare «%s» su se stesso",
        "Impossibile sostituire «%s»: non è stato possibile rimuovere il file esistente",
        "La nuova copia è stata caricata come «%s», ma non è stato possibile rinominarla in «%s»",
    ],
    "ja": [
        "フォルダー「%s」を、フォルダーではない「%s」で上書きすることはできません",
        "「%s」をそれ自身の上に移動することはできません",
        "「%s」を置き換えられません: 既存のファイルを削除できませんでした",
        "新しいコピーは「%s」としてアップロードされましたが、「%s」に名前を変更できませんでした",
    ],
    "ko": [
        "폴더 \"%s\"을(를) 폴더가 아닌 \"%s\"(으)로 덮어쓸 수 없습니다",
        "\"%s\"을(를) 자기 자신 위로 이동할 수 없습니다",
        "\"%s\"을(를) 바꿀 수 없습니다: 기존 파일을 삭제하지 못했습니다",
        "새 사본이 \"%s\"(으)로 업로드되었지만 이름을 \"%s\"(으)로 바꾸지 못했습니다",
    ],
    "nb": [
        "Mappen «%s» kan ikke overskrives med «%s», som ikke er en mappe",
        "«%s» kan ikke flyttes oppå seg selv",
        "«%s» kan ikke erstattes: den eksisterende filen kunne ikke fjernes",
        "Den nye kopien ble lastet opp som «%s», men kunne ikke gis nytt navn til «%s»",
    ],
    "nl": [
        "De map ‘%s’ kan niet worden overschreven door ‘%s’, omdat dat geen map is",
        "‘%s’ kan niet naar zichzelf worden verplaatst",
        "‘%s’ kan niet worden vervangen: het bestaande bestand kon niet worden verwijderd",
        "De nieuwe kopie is geüpload als ‘%s’, maar kon niet worden hernoemd naar ‘%s’",
    ],
    "nn": [
        "Mappa «%s» kan ikkje overskrivast med «%s», som ikkje er ei mappe",
        "«%s» kan ikkje flyttast oppå seg sjølv",
        "«%s» kan ikkje erstattast: den eksisterande fila kunne ikkje fjernast",
        "Den nye kopien vart lasta opp som «%s», men kunne ikkje få nytt namn til «%s»",
    ],
    "pl": [
        "Nie można zastąpić folderu „%s” elementem „%s”, który nie jest folderem",
        "Nie można przenieść „%s” na niego samego",
        "Nie można zastąpić „%s”: nie udało się usunąć istniejącego pliku",
        "Nowa kopia została przesłana jako „%s”, ale nie udało się zmienić jej nazwy na „%s”",
    ],
    "pt": [
        "Não é possível substituir a pasta \"%s\" por \"%s\", que não é uma pasta",
        "Não é possível mover \"%s\" para cima de si próprio",
        "Não é possível substituir \"%s\": não foi possível remover o ficheiro existente",
        "A nova cópia foi carregada como \"%s\", mas não foi possível mudar o nome para \"%s\"",
    ],
    "pt_BR": [
        "Não é possível substituir a pasta \"%s\" por \"%s\", que não é uma pasta",
        "Não é possível mover \"%s\" sobre ele mesmo",
        "Não é possível substituir \"%s\": não foi possível remover o arquivo existente",
        "A nova cópia foi enviada como \"%s\", mas não foi possível renomeá-la para \"%s\"",
    ],
    "ro": [
        "Dosarul „%s” nu poate fi suprascris cu „%s”, care nu este un dosar",
        "„%s” nu poate fi mutat peste el însuși",
        "„%s” nu poate fi înlocuit: fișierul existent nu a putut fi eliminat",
        "Noua copie a fost încărcată ca „%s”, dar nu a putut fi redenumită în „%s”",
    ],
    "ru": [
        "Невозможно заменить папку «%s» элементом «%s», который не является папкой",
        "Невозможно переместить «%s» в самого себя",
        "Невозможно заменить «%s»: не удалось удалить существующий файл",
        "Новая копия загружена как «%s», но переименовать её в «%s» не удалось",
    ],
    "sk": [
        "Priečinok „%s“ nemožno prepísať položkou „%s“, ktorá nie je priečinkom",
        "„%s“ nemožno presunúť sám na seba",
        "„%s“ nemožno nahradiť: existujúci súbor sa nepodarilo odstrániť",
        "Nová kópia bola nahraná ako „%s“, ale nepodarilo sa ju premenovať na „%s“",
    ],
    "sl": [
        "Mape »%s« ni mogoče prepisati z »%s«, ki ni mapa",
        "»%s« ni mogoče premakniti nase",
        "»%s« ni mogoče zamenjati: obstoječe datoteke ni bilo mogoče odstraniti",
        "Nova kopija je bila naložena kot »%s«, vendar je ni bilo mogoče preimenovati v »%s«",
    ],
    "sr": [
        "Фасцикла „%s” не може да се замени ставком „%s”, која није фасцикла",
        "„%s” не може да се премести сам на себе",
        "„%s” не може да се замени: постојећа датотека није могла да се уклони",
        "Нова копија је отпремљена као „%s”, али није могла да се преименује у „%s”",
    ],
    "sr@latin": [
        "Fascikla „%s” ne može da se zameni stavkom „%s”, koja nije fascikla",
        "„%s” ne može da se premesti sam na sebe",
        "„%s” ne može da se zameni: postojeća datoteka nije mogla da se ukloni",
        "Nova kopija je otpremljena kao „%s”, ali nije mogla da se preimenuje u „%s”",
    ],
    "tr": [
        "\"%s\" klasörünün üzerine klasör olmayan \"%s\" yazılamaz",
        "\"%s\" kendi üzerine taşınamaz",
        "\"%s\" değiştirilemiyor: mevcut dosya kaldırılamadı",
        "Yeni kopya \"%s\" olarak yüklendi ancak adı \"%s\" olarak değiştirilemedi",
    ],
    "uk": [
        "Неможливо замінити теку «%s» елементом «%s», який не є текою",
        "Неможливо перемістити «%s» на самого себе",
        "Неможливо замінити «%s»: не вдалося видалити наявний файл",
        "Нову копію вивантажено як «%s», але перейменувати її на «%s» не вдалося",
    ],
    "zh_CN": [
        "无法覆盖文件夹“%s”：“%s”不是文件夹",
        "无法将“%s”移动到其自身",
        "无法替换“%s”：未能删除现有文件",
        "新副本已上传为“%s”，但未能重命名为“%s”",
    ],
    "zh_TW": [
        "無法覆寫資料夾「%s」：「%s」不是資料夾",
        "無法將「%s」移動到其自身",
        "無法取代「%s」：未能刪除現有檔案",
        "新副本已上傳為「%s」，但未能重新命名為「%s」",
    ],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
        for msgid, msgstr in zip(IDS, strs):
            assert msgstr.count("%s") == msgid.count("%s"), (lang, msgstr)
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
