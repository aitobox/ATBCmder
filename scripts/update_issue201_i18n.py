#!/usr/bin/env python3
"""Add issue #201 uninstall partial-success strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/system_tools/uninstall_panel.py"

IDS = [
    "Uninstall Partially Completed",
    '%1 was moved to the Trash, but its leftover files could not be removed. Click "Delete Remnants Only" to try again.',
    "%1 was moved to the Trash, but its leftover files could not be removed. Scan again to remove them.",
]

# The quoted button name matches each locale's existing "Delete Remnants Only" translation.
TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["اكتملت إزالة التثبيت جزئيًا",
           'نُقل %1 إلى سلة المهملات، لكن تعذّرت إزالة ملفاته المتبقية. انقر على "Delete Remnants Only" للمحاولة مجددًا.',
           "نُقل %1 إلى سلة المهملات، لكن تعذّرت إزالة ملفاته المتبقية. أعد الفحص لإزالتها."],
    "be": ["Выдаленне выканана часткова",
           "%1 перамешчана ў Сметніцу, але рэшткавыя файлы выдаліць не ўдалося. Націсніце «Выдаліць толькі рэшткі», каб паспрабаваць зноў.",
           "%1 перамешчана ў Сметніцу, але рэшткавыя файлы выдаліць не ўдалося. Скануйце зноў, каб выдаліць іх."],
    "bg": ["Деинсталирането е частично завършено",
           "%1 беше преместено в Кошчето, но остатъчните му файлове не можаха да бъдат премахнати. Щракнете върху „Изтриване само на остатъците“, за да опитате отново.",
           "%1 беше преместено в Кошчето, но остатъчните му файлове не можаха да бъдат премахнати. Сканирайте отново, за да ги премахнете."],
    "ca": ["Desinstal·lació completada parcialment",
           "%1 s'ha mogut a la Paperera, però no s'han pogut eliminar els fitxers residuals. Feu clic a «Suprimeix només les restes» per tornar-ho a provar.",
           "%1 s'ha mogut a la Paperera, però no s'han pogut eliminar els fitxers residuals. Torneu a analitzar per eliminar-los."],
    "cs": ["Odinstalace dokončena jen částečně",
           "%1 byla přesunuta do Koše, ale zbylé soubory se nepodařilo odstranit. Klepnutím na „Smazat pouze zbytky“ to zkuste znovu.",
           "%1 byla přesunuta do Koše, ale zbylé soubory se nepodařilo odstranit. Proveďte nové skenování a odstraňte je."],
    "da": ["Afinstallation delvist fuldført",
           "%1 blev flyttet til papirkurven, men de resterende filer kunne ikke fjernes. Klik på “Slet kun rester” for at prøve igen.",
           "%1 blev flyttet til papirkurven, men de resterende filer kunne ikke fjernes. Scan igen for at fjerne dem."],
    "de": ["Deinstallation teilweise abgeschlossen",
           "%1 wurde in den Papierkorb verschoben, aber die Restdateien konnten nicht entfernt werden. Klicken Sie auf „Nur Restdateien löschen“, um es erneut zu versuchen.",
           "%1 wurde in den Papierkorb verschoben, aber die Restdateien konnten nicht entfernt werden. Scannen Sie erneut, um sie zu entfernen."],
    "el": ["Η απεγκατάσταση ολοκληρώθηκε εν μέρει",
           "Το %1 μετακινήθηκε στον Κάδο, αλλά τα υπολειπόμενα αρχεία του δεν ήταν δυνατό να αφαιρεθούν. Κάντε κλικ στο «Διαγραφή μόνο υπολειμμάτων» για να δοκιμάσετε ξανά.",
           "Το %1 μετακινήθηκε στον Κάδο, αλλά τα υπολειπόμενα αρχεία του δεν ήταν δυνατό να αφαιρεθούν. Σαρώστε ξανά για να τα αφαιρέσετε."],
    "es": ["Desinstalación completada parcialmente",
           "%1 se ha movido a la Papelera, pero no se han podido eliminar sus archivos residuales. Haga clic en «Eliminar solo archivos residuales» para volver a intentarlo.",
           "%1 se ha movido a la Papelera, pero no se han podido eliminar sus archivos residuales. Vuelva a analizar para eliminarlos."],
    "fr": ["Désinstallation partiellement terminée",
           "%1 a été placé dans la Corbeille, mais ses fichiers résiduels n'ont pas pu être supprimés. Cliquez sur « Supprimer uniquement les résidus » pour réessayer.",
           "%1 a été placé dans la Corbeille, mais ses fichiers résiduels n'ont pas pu être supprimés. Relancez l'analyse pour les supprimer."],
    "hr": ["Deinstalacija je djelomično dovršena",
           "%1 premješten je u Smeće, ali preostale datoteke nije bilo moguće ukloniti. Kliknite „Izbriši samo ostatke” za ponovni pokušaj.",
           "%1 premješten je u Smeće, ali preostale datoteke nije bilo moguće ukloniti. Ponovno skenirajte kako biste ih uklonili."],
    "hu": ["Az eltávolítás részben befejeződött",
           "A(z) %1 a Kukába került, de a maradványfájlokat nem sikerült eltávolítani. Kattintson a „Csak a maradványok törlése” gombra az újrapróbáláshoz.",
           "A(z) %1 a Kukába került, de a maradványfájlokat nem sikerült eltávolítani. Végezzen új vizsgálatot az eltávolításukhoz."],
    "it": ["Disinstallazione completata parzialmente",
           "%1 è stato spostato nel Cestino, ma non è stato possibile rimuovere i file residui. Fai clic su «Elimina solo i resti» per riprovare.",
           "%1 è stato spostato nel Cestino, ma non è stato possibile rimuovere i file residui. Esegui una nuova scansione per rimuoverli."],
    "ja": ["アンインストールは一部のみ完了しました",
           "%1 はゴミ箱に移動しましたが、残余ファイルを削除できませんでした。「残余ファイルのみ削除」をクリックして再試行してください。",
           "%1 はゴミ箱に移動しましたが、残余ファイルを削除できませんでした。再スキャンしてから削除してください。"],
    "ko": ["제거가 일부만 완료됨",
           "%1을(를) 휴지통으로 옮겼지만 잔여 파일을 삭제하지 못했습니다. ‘잔여 파일만 삭제’를 클릭하여 다시 시도하세요.",
           "%1을(를) 휴지통으로 옮겼지만 잔여 파일을 삭제하지 못했습니다. 다시 스캔한 후 삭제하세요."],
    "nb": ["Avinstallering delvis fullført",
           "%1 ble flyttet til papirkurven, men gjenværende filer kunne ikke fjernes. Klikk på «Slett kun rester» for å prøve igjen.",
           "%1 ble flyttet til papirkurven, men gjenværende filer kunne ikke fjernes. Skann på nytt for å fjerne dem."],
    "nl": ["Verwijdering gedeeltelijk voltooid",
           "%1 is naar de Prullenmand verplaatst, maar de achtergebleven bestanden konden niet worden verwijderd. Klik op ‘Alleen restanten verwijderen’ om het opnieuw te proberen.",
           "%1 is naar de Prullenmand verplaatst, maar de achtergebleven bestanden konden niet worden verwijderd. Scan opnieuw om ze te verwijderen."],
    "nn": ["Avinstalleringa er delvis fullført",
           "%1 vart flytta til papirkorga, men attverande filer kunne ikkje fjernast. Klikk på «Slett kun rester» for å prøva igjen.",
           "%1 vart flytta til papirkorga, men attverande filer kunne ikkje fjernast. Skann på nytt for å fjerna dei."],
    "pl": ["Dezinstalacja ukończona częściowo",
           "%1 przeniesiono do Kosza, ale nie udało się usunąć pozostałych plików. Kliknij „Usuń tylko pozostałości”, aby spróbować ponownie.",
           "%1 przeniesiono do Kosza, ale nie udało się usunąć pozostałych plików. Przeskanuj ponownie, aby je usunąć."],
    "pt": ["Desinstalação parcialmente concluída",
           "%1 foi movido para o Lixo, mas não foi possível remover os ficheiros residuais. Clique em «Excluir apenas restos» para tentar novamente.",
           "%1 foi movido para o Lixo, mas não foi possível remover os ficheiros residuais. Analise novamente para os remover."],
    "pt_BR": ["Desinstalação concluída parcialmente",
              "%1 foi movido para a Lixeira, mas não foi possível remover os arquivos residuais. Clique em “Excluir apenas restos” para tentar novamente.",
              "%1 foi movido para a Lixeira, mas não foi possível remover os arquivos residuais. Verifique novamente para removê-los."],
    "ro": ["Dezinstalare finalizată parțial",
           "%1 a fost mutat în Coș, dar fișierele reziduale nu au putut fi eliminate. Faceți clic pe „Ștergeți numai resturile” pentru a încerca din nou.",
           "%1 a fost mutat în Coș, dar fișierele reziduale nu au putut fi eliminate. Scanați din nou pentru a le elimina."],
    "ru": ["Удаление выполнено частично",
           "%1 перемещено в Корзину, но остаточные файлы удалить не удалось. Нажмите «Удалить только остаточные файлы», чтобы повторить попытку.",
           "%1 перемещено в Корзину, но остаточные файлы удалить не удалось. Выполните повторное сканирование, чтобы удалить их."],
    "sk": ["Odinštalovanie dokončené len čiastočne",
           "%1 bola presunutá do Koša, ale zvyšné súbory sa nepodarilo odstrániť. Kliknutím na „Odstrániť len zvyšky“ to skúste znova.",
           "%1 bola presunutá do Koša, ale zvyšné súbory sa nepodarilo odstrániť. Vykonajte nové skenovanie a odstráňte ich."],
    "sl": ["Odstranitev je delno dokončana",
           "%1 je bil premaknjen v Koš, vendar preostalih datotek ni bilo mogoče odstraniti. Kliknite »Izbriši samo ostanke« za ponoven poskus.",
           "%1 je bil premaknjen v Koš, vendar preostalih datotek ni bilo mogoče odstraniti. Znova preglejte, da jih odstranite."],
    "sr": ["Деинсталација је делимично довршена",
           "%1 је премештен у Отпад, али преостале датотеке није било могуће уклонити. Кликните на „Избриши само остатке” да бисте покушали поново.",
           "%1 је премештен у Отпад, али преостале датотеке није било могуће уклонити. Поново скенирајте да бисте их уклонили."],
    "sr@latin": ["Deinstalacija je delimično dovršena",
                 "%1 je premešten u Otpad, ali preostale datoteke nije bilo moguće ukloniti. Kliknite na „Izbriši samo ostatke” da biste pokušali ponovo.",
                 "%1 je premešten u Otpad, ali preostale datoteke nije bilo moguće ukloniti. Ponovo skenirajte da biste ih uklonili."],
    "tr": ["Kaldırma Kısmen Tamamlandı",
           "%1 Çöp Sepeti'ne taşındı, ancak artık dosyaları kaldırılamadı. Yeniden denemek için “Yalnızca Kalıntıları Sil” düğmesine tıklayın.",
           "%1 Çöp Sepeti'ne taşındı, ancak artık dosyaları kaldırılamadı. Bunları kaldırmak için yeniden tarayın."],
    "uk": ["Видалення виконано частково",
           "%1 переміщено до Смітника, але залишкові файли видалити не вдалося. Натисніть «Видалити лише залишки», щоб спробувати ще раз.",
           "%1 переміщено до Смітника, але залишкові файли видалити не вдалося. Проскануйте ще раз, щоб видалити їх."],
    "zh_CN": ["卸载仅部分完成",
              "%1 已移到废纸篓，但其残留文件未能删除。请点按“仅删除残留文件”重试。",
              "%1 已移到废纸篓，但其残留文件未能删除。请重新扫描后再删除。"],
    "zh_TW": ["解除安裝僅部分完成",
              "%1 已移至垃圾桶，但其殘留檔案未能刪除。請按一下「僅刪除殘留檔案」重試。",
              "%1 已移至垃圾桶，但其殘留檔案未能刪除。請重新掃描後再刪除。"],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
        for msgid, msgstr in zip(IDS, strs):
            assert msgstr.count("%1") == msgid.count("%1"), (lang, msgstr)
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
