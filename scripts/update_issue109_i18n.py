#!/usr/bin/env python3
"""Add issue #109 stream-move safety strings to the .pot and all 31 locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

SELF_MOVE = 'Cannot move folder \\"%s\\" into itself.'
NOT_MOVED = "%d file(s) could not be moved and remain in the source folder."
DELETE_ERR = "Error deleting file: "

# lang: (SELF_MOVE, NOT_MOVED, DELETE_ERR) — msgstr literals, quotes already escaped
TRANSLATIONS: dict[str, tuple[str, str, str]] = {
    "ar": ('لا يمكن نقل المجلد \\"%s\\" إلى داخل نفسه.', "تعذّر نقل %d ملف(ات) وبقيت في المجلد المصدر.", "خطأ في حذف الملف: "),
    "be": ('Немагчыма перамясціць папку \\"%s\\" у саму сябе.', "Не ўдалося перамясціць файлаў: %d; яны засталіся ў зыходнай папцы.", "Памылка выдалення файла: "),
    "bg": ('Папката \\"%s\\" не може да бъде преместена в самата себе си.', "%d файл(а) не можаха да бъдат преместени и остават в изходната папка.", "Грешка при изтриване на файл: "),
    "ca": ('No es pot moure la carpeta \\"%s\\" dins de si mateixa.', "No s\'han pogut moure %d fitxer(s); romanen a la carpeta d\'origen.", "Error en suprimir el fitxer: "),
    "cs": ('Složku \\"%s\\" nelze přesunout do sebe sama.', "Nepodařilo se přesunout souborů: %d; zůstávají ve zdrojové složce.", "Chyba při mazání souboru: "),
    "da": ('Mappen \\"%s\\" kan ikke flyttes ind i sig selv.', "%d fil(er) kunne ikke flyttes og ligger stadig i kildemappen.", "Fejl ved sletning af fil: "),
    "de": ('Der Ordner \\"%s\\" kann nicht in sich selbst verschoben werden.', "%d Datei(en) konnten nicht verschoben werden und verbleiben im Quellordner.", "Fehler beim Löschen der Datei: "),
    "el": ('Ο φάκελος \\"%s\\" δεν μπορεί να μετακινηθεί μέσα στον εαυτό του.', "Δεν ήταν δυνατή η μετακίνηση %d αρχείων· παραμένουν στον φάκελο προέλευσης.", "Σφάλμα διαγραφής αρχείου: "),
    "es": ('No se puede mover la carpeta \\"%s\\" dentro de sí misma.', "No se pudieron mover %d archivo(s); permanecen en la carpeta de origen.", "Error al eliminar el archivo: "),
    "fr": ('Impossible de déplacer le dossier \\"%s\\" dans lui-même.', "%d fichier(s) n\'ont pas pu être déplacés et restent dans le dossier source.", "Erreur lors de la suppression du fichier : "),
    "hr": ('Mapu \\"%s\\" nije moguće premjestiti u samu sebe.', "Nije uspjelo premještanje datoteka: %d; ostaju u izvornoj mapi.", "Pogreška pri brisanju datoteke: "),
    "hu": ('A(z) \\"%s\\" mappa nem helyezhető át önmagába.', "%d fájlt nem sikerült áthelyezni, ezek a forrásmappában maradtak.", "Hiba a fájl törlésekor: "),
    "it": ('Impossibile spostare la cartella \\"%s\\" all\'interno di se stessa.', "Impossibile spostare %d file; restano nella cartella di origine.", "Errore durante l\'eliminazione del file: "),
    "ja": ('フォルダー \\"%s\\" をそれ自身の中へ移動することはできません。', "%d 個のファイルを移動できなかったため、移動元フォルダーに残っています。", "ファイルの削除エラー: "),
    "ko": ('폴더 \\"%s\\"을(를) 자기 자신 안으로 이동할 수 없습니다.', "파일 %d개를 이동하지 못해 원본 폴더에 남아 있습니다.", "파일 삭제 오류: "),
    "nb": ('Mappen \\"%s\\" kan ikke flyttes inn i seg selv.', "%d fil(er) kunne ikke flyttes og ligger fortsatt i kildemappen.", "Feil ved sletting av fil: "),
    "nl": ('De map \\"%s\\" kan niet in zichzelf worden verplaatst.', "%d bestand(en) konden niet worden verplaatst en blijven in de bronmap.", "Fout bij verwijderen van bestand: "),
    "nn": ('Mappa \\"%s\\" kan ikkje flyttast inn i seg sjølv.', "%d fil(er) kunne ikkje flyttast og ligg framleis i kjeldemappa.", "Feil ved sletting av fil: "),
    "pl": ('Nie można przenieść folderu \\"%s\\" do niego samego.', "Nie udało się przenieść plików: %d; pozostają w folderze źródłowym.", "Błąd usuwania pliku: "),
    "pt": ('Não é possível mover a pasta \\"%s\\" para dentro de si própria.', "Não foi possível mover %d ficheiro(s); permanecem na pasta de origem.", "Erro ao eliminar o ficheiro: "),
    "pt_BR": ('Não é possível mover a pasta \\"%s\\" para dentro dela mesma.', "Não foi possível mover %d arquivo(s); eles permanecem na pasta de origem.", "Erro ao excluir o arquivo: "),
    "ro": ('Folderul \\"%s\\" nu poate fi mutat în el însuși.', "%d fișier(e) nu au putut fi mutate și rămân în folderul sursă.", "Eroare la ștergerea fișierului: "),
    "ru": ('Невозможно переместить папку \\"%s\\" в саму себя.', "Не удалось переместить файлов: %d; они остались в исходной папке.", "Ошибка удаления файла: "),
    "sk": ('Priečinok \\"%s\\" nemožno presunúť do seba samého.', "Nepodarilo sa presunúť súborov: %d; zostávajú v zdrojovom priečinku.", "Chyba pri odstraňovaní súboru: "),
    "sl": ('Mape \\"%s\\" ni mogoče premakniti same vase.', "Datotek ni bilo mogoče premakniti: %d; ostajajo v izvorni mapi.", "Napaka pri brisanju datoteke: "),
    "sr": ('Фасцикла \\"%s\\" не може да се премести у саму себе.', "Није успело премештање датотека: %d; остају у изворној фасцикли.", "Грешка при брисању датотеке: "),
    "sr@latin": ('Fascikla \\"%s\\" ne može da se premesti u samu sebe.', "Nije uspelo premeštanje datoteka: %d; ostaju u izvornoj fascikli.", "Greška pri brisanju datoteke: "),
    "tr": ('\\"%s\\" klasörü kendi içine taşınamaz.', "%d dosya taşınamadı ve kaynak klasörde kaldı.", "Dosya silinirken hata: "),
    "uk": ('Неможливо перемістити теку \\"%s\\" саму в себе.', "Не вдалося перемістити файлів: %d; вони залишилися у вихідній теці.", "Помилка видалення файлу: "),
    "zh_CN": ('无法将文件夹“%s”移动到其自身内部。', "有 %d 个文件未能移动，已保留在源文件夹中。", "删除文件出错："),
    "zh_TW": ('無法將資料夾「%s」移動到其自身內部。', "有 %d 個檔案未能移動，已保留在來源資料夾中。", "刪除檔案發生錯誤："),
}

REF = "#: src/atbcmder/core/stream_copy_worker.py"


def _entry(msgid: str, msgstr: str) -> str:
    return f'\n{REF}\nmsgid "{msgid}"\nmsgstr "{msgstr}"\n'


def _append_missing(path: Path, pairs: list[tuple[str, str]]) -> int:
    content = path.read_text(encoding="utf-8")
    added = 0
    for msgid, msgstr in pairs:
        if f'msgid "{msgid}"' in content:
            continue
        content = content.rstrip("\n") + "\n" + _entry(msgid, msgstr)
        added += 1
    path.write_text(content, encoding="utf-8")
    return added


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    ids = [SELF_MOVE, NOT_MOVED, DELETE_ERR]
    n = _append_missing(locale_dir / "atbcmder.pot", [(i, "") for i in ids])
    print(f"[pot     ] added {n}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _append_missing(po_path, list(zip(ids, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] added {n}, compiled {count}")


if __name__ == "__main__":
    main()
