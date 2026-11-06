#!/usr/bin/env python3
"""Add issue #122 image-editor save messages to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "Overwrite Original",
    "Overwrite the original image '%s'?\nThis cannot be undone after saving.",
    "Cannot save '%s': unsupported image format.",
    "Cannot encode the image as %s.",
]

TRANSLATIONS: dict[str, tuple[str, str, str, str]] = {
    'ar': ('استبدال الأصل',
           "هل تريد استبدال الصورة الأصلية '%s'؟\nلا يمكن التراجع عن ذلك بعد الحفظ.",
           "تعذّر حفظ '%s': تنسيق الصورة غير مدعوم.",
           'تعذّر ترميز الصورة بتنسيق %s.'),
    'be': ('Перазапісаць арыгінал',
           "Перазапісаць арыгінальны відарыс '%s'?\nПасля захавання гэта нельга будзе адрабіць.",
           "Не ўдалося захаваць '%s': фармат відарыса не падтрымліваецца.",
           'Не ўдалося закадаваць відарыс у фармаце %s.'),
    'bg': ('Презаписване на оригинала',
           "Да се презапише ли оригиналното изображение '%s'?\nСлед запазване това не може да бъде отменено.",
           "'%s' не може да бъде запазен: форматът на изображението не се поддържа.",
           'Изображението не може да бъде кодирано във формат %s.'),
    'ca': ("Sobreescriu l'original",
           "Voleu sobreescriure la imatge original '%s'?\nUn cop desada, no es podrà desfer.",
           "No s'ha pogut desar '%s': el format d'imatge no és compatible.",
           "No s'ha pogut codificar la imatge com a %s."),
    'cs': ('Přepsat originál',
           "Přepsat původní obrázek '%s'?\nPo uložení to nelze vrátit zpět.",
           "Soubor '%s' nelze uložit: nepodporovaný formát obrázku.",
           'Obrázek nelze zakódovat do formátu %s.'),
    'da': ('Overskriv originalen',
           "Vil du overskrive det originale billede '%s'?\nDet kan ikke fortrydes, når det er gemt.",
           "Kan ikke gemme '%s': billedformatet understøttes ikke.",
           'Billedet kan ikke kodes som %s.'),
    'de': ('Original überschreiben',
           "Das Originalbild '%s' überschreiben?\nNach dem Speichern lässt sich das nicht rückgängig machen.",
           "'%s' kann nicht gespeichert werden: Das Bildformat wird nicht unterstützt.",
           'Das Bild kann nicht als %s kodiert werden.'),
    'el': ('Αντικατάσταση πρωτοτύπου',
           "Να αντικατασταθεί η αρχική εικόνα '%s';\nΜετά την αποθήκευση δεν θα είναι δυνατή η αναίρεση.",
           "Δεν είναι δυνατή η αποθήκευση του '%s': η μορφή εικόνας δεν υποστηρίζεται.",
           'Δεν είναι δυνατή η κωδικοποίηση της εικόνας ως %s.'),
    'es': ('Sobrescribir el original',
           "¿Desea sobrescribir la imagen original '%s'?\nUna vez guardada, no se podrá deshacer.",
           "No se puede guardar '%s': formato de imagen no compatible.",
           'No se puede codificar la imagen como %s.'),
    'fr': ("Écraser l'original",
           "Écraser l'image d'origine « %s » ?\nUne fois enregistrée, cette action est irréversible.",
           "Impossible d'enregistrer « %s » : format d'image non pris en charge.",
           "Impossible d'encoder l'image au format %s."),
    'hr': ('Prepiši izvornik',
           "Prepisati izvornu sliku '%s'?\nNakon spremanja to se ne može poništiti.",
           "Nije moguće spremiti '%s': format slike nije podržan.",
           'Sliku nije moguće kodirati kao %s.'),
    'hu': ('Eredeti felülírása',
           "Felülírja az eredeti képet ('%s')?\nMentés után ez nem vonható vissza.",
           "A(z) '%s' nem menthető: nem támogatott képformátum.",
           'A kép nem kódolható %s formátumba.'),
    'it': ("Sovrascrivi l'originale",
           "Sovrascrivere l'immagine originale '%s'?\nDopo il salvataggio non sarà possibile annullare.",
           "Impossibile salvare '%s': formato immagine non supportato.",
           "Impossibile codificare l'immagine come %s."),
    'ja': ('元の画像を上書き',
           "元の画像「%s」を上書きしますか？\n保存すると元に戻せません。",
           "「%s」を保存できません：対応していない画像形式です。",
           '画像を %s 形式にエンコードできません。'),
    'ko': ('원본 덮어쓰기',
           "원본 이미지 '%s'을(를) 덮어쓰시겠습니까?\n저장한 후에는 되돌릴 수 없습니다.",
           "'%s'을(를) 저장할 수 없습니다: 지원하지 않는 이미지 형식입니다.",
           '이미지를 %s 형식으로 인코딩할 수 없습니다.'),
    'nb': ('Overskriv originalen',
           "Vil du overskrive originalbildet «%s»?\nDette kan ikke angres etter lagring.",
           "Kan ikke lagre «%s»: bildeformatet støttes ikke.",
           'Kan ikke kode bildet som %s.'),
    'nl': ('Origineel overschrijven',
           "De originele afbeelding '%s' overschrijven?\nNa het opslaan kan dit niet ongedaan worden gemaakt.",
           "Kan '%s' niet opslaan: afbeeldingsformaat wordt niet ondersteund.",
           'Kan de afbeelding niet coderen als %s.'),
    'nn': ('Skriv over originalen',
           "Vil du skrive over originalbiletet «%s»?\nDette kan ikkje angrast etter lagring.",
           "Kan ikkje lagre «%s»: biletformatet er ikkje støtta.",
           'Kan ikkje koda biletet som %s.'),
    'pl': ('Zastąp oryginał',
           "Zastąpić oryginalny obraz '%s'?\nPo zapisaniu nie będzie można tego cofnąć.",
           "Nie można zapisać '%s': nieobsługiwany format obrazu.",
           'Nie można zakodować obrazu jako %s.'),
    'pt': ('Substituir o original',
           "Substituir a imagem original '%s'?\nDepois de guardar, não será possível anular.",
           "Não é possível guardar '%s': formato de imagem não suportado.",
           'Não é possível codificar a imagem como %s.'),
    'pt_BR': ('Substituir o original',
              "Substituir a imagem original '%s'?\nDepois de salvar, não será possível desfazer.",
              "Não foi possível salvar '%s': formato de imagem não suportado.",
              'Não foi possível codificar a imagem como %s.'),
    'ro': ('Suprascrie originalul',
           "Suprascrieți imaginea originală „%s”?\nDupă salvare, acțiunea nu mai poate fi anulată.",
           "„%s” nu poate fi salvat: format de imagine neacceptat.",
           'Imaginea nu poate fi codificată ca %s.'),
    'ru': ('Перезаписать оригинал',
           "Перезаписать исходное изображение «%s»?\nПосле сохранения это нельзя будет отменить.",
           "Не удалось сохранить «%s»: формат изображения не поддерживается.",
           'Не удалось закодировать изображение в формате %s.'),
    'sk': ('Prepísať originál',
           "Prepísať pôvodný obrázok '%s'?\nPo uložení to nebude možné vrátiť späť.",
           "Súbor '%s' nemožno uložiť: nepodporovaný formát obrázka.",
           'Obrázok nemožno zakódovať do formátu %s.'),
    'sl': ('Prepiši izvirnik',
           "Ali želite prepisati izvirno sliko '%s'?\nPo shranjevanju tega ni mogoče razveljaviti.",
           "Datoteke '%s' ni mogoče shraniti: oblika slike ni podprta.",
           'Slike ni mogoče kodirati kot %s.'),
    'sr': ('Препиши оригинал',
           "Да ли желите да препишете оригиналну слику „%s”?\nНакон чувања ово се не може опозвати.",
           "Није могуће сачувати „%s”: формат слике није подржан.",
           'Није могуће кодирати слику као %s.'),
    'sr@latin': ('Prepiši original',
                 "Da li želite da prepišete originalnu sliku „%s”?\nNakon čuvanja ovo se ne može opozvati.",
                 "Nije moguće sačuvati „%s”: format slike nije podržan.",
                 'Nije moguće kodirati sliku kao %s.'),
    'tr': ('Orijinalin üzerine yaz',
           "Orijinal görüntü '%s' üzerine yazılsın mı?\nKaydettikten sonra bu işlem geri alınamaz.",
           "'%s' kaydedilemiyor: görüntü biçimi desteklenmiyor.",
           'Görüntü %s olarak kodlanamıyor.'),
    'uk': ('Перезаписати оригінал',
           "Перезаписати оригінальне зображення «%s»?\nПісля збереження це не можна буде скасувати.",
           "Не вдалося зберегти «%s»: формат зображення не підтримується.",
           'Не вдалося закодувати зображення у форматі %s.'),
    'zh_CN': ('覆盖原图',
              "要覆盖原图“%s”吗？\n保存后将无法撤销。",
              "无法保存“%s”：不支持该图片格式。",
              '无法将图片编码为 %s 格式。'),
    'zh_TW': ('覆寫原圖',
              "要覆寫原始圖片「%s」嗎？\n儲存後將無法復原。",
              "無法儲存「%s」：不支援此圖片格式。",
              '無法將圖片編碼為 %s 格式。'),
}

REF = "#: src/atbcmder/ui/image_editor.py"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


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
