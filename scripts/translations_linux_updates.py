"""Curated translations for the Linux self-update strings (Epic #420, #433-#434) in every catalog.

Run ``python -m scripts.translations_linux_updates`` after ``scripts.sync_catalogs`` to write these
msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty msgstrs are filled;
existing translations are never overwritten. ``sr@latin`` is transliterated from ``sr``.
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.translations_rar_support import _ENTRY_RE, _decode

MSGIDS = (
    "The update archive is not valid.",
    "The update location is not writable.",
    "The update's signature could not be verified.",
    "This update cannot be installed automatically on this system.",
)

ROWS: dict[str, tuple[str, ...]] = {
    "ar": (
        "أرشيف التحديث غير صالح.",
        "لا يمكن الكتابة في موقع التحديث.",
        "تعذّر التحقق من توقيع التحديث.",
        "لا يمكن تثبيت هذا التحديث تلقائيًا على هذا النظام.",
    ),
    "be": (
        "Архіў абнаўлення несапраўдны.",
        "Немагчыма запісаць у месца абнаўлення.",
        "Не ўдалося праверыць подпіс абнаўлення.",
        "Гэта абнаўленне немагчыма ўсталяваць аўтаматычна ў гэтай сістэме.",
    ),
    "bg": (
        "Архивът на актуализацията не е валиден.",
        "Мястото на актуализацията не позволява запис.",
        "Подписът на актуализацията не можа да бъде проверен.",
        "Тази актуализация не може да се инсталира автоматично на тази система.",
    ),
    "ca": (
        "L'arxiu de l'actualització no és vàlid.",
        "No es pot escriure a la ubicació de l'actualització.",
        "No s'ha pogut verificar la signatura de l'actualització.",
        "Aquesta actualització no es pot instal·lar automàticament en aquest sistema.",
    ),
    "cs": (
        "Archiv aktualizace není platný.",
        "Do umístění aktualizace nelze zapisovat.",
        "Podpis aktualizace se nepodařilo ověřit.",
        "Tuto aktualizaci nelze v tomto systému nainstalovat automaticky.",
    ),
    "da": (
        "Opdateringsarkivet er ugyldigt.",
        "Der kan ikke skrives til opdateringens placering.",
        "Opdateringens signatur kunne ikke bekræftes.",
        "Denne opdatering kan ikke installeres automatisk på dette system.",
    ),
    "de": (
        "Das Update-Archiv ist ungültig.",
        "Der Speicherort des Updates ist nicht beschreibbar.",
        "Die Signatur des Updates konnte nicht überprüft werden.",
        "Dieses Update kann auf diesem System nicht automatisch installiert werden.",
    ),
    "el": (
        "Το αρχείο της ενημέρωσης δεν είναι έγκυρο.",
        "Δεν είναι δυνατή η εγγραφή στη θέση της ενημέρωσης.",
        "Δεν ήταν δυνατή η επαλήθευση της υπογραφής της ενημέρωσης.",
        "Αυτή η ενημέρωση δεν μπορεί να εγκατασταθεί αυτόματα σε αυτό το σύστημα.",
    ),
    "es": (
        "El archivo de la actualización no es válido.",
        "No se puede escribir en la ubicación de la actualización.",
        "No se pudo verificar la firma de la actualización.",
        "Esta actualización no se puede instalar automáticamente en este sistema.",
    ),
    "fr": (
        "L'archive de la mise à jour n'est pas valide.",
        "L'emplacement de la mise à jour n'est pas accessible en écriture.",
        "La signature de la mise à jour n'a pas pu être vérifiée.",
        "Cette mise à jour ne peut pas être installée automatiquement sur ce système.",
    ),
    "hr": (
        "Arhiva ažuriranja nije valjana.",
        "U lokaciju ažuriranja nije moguće pisati.",
        "Potpis ažuriranja nije moguće provjeriti.",
        "Ovo ažuriranje nije moguće automatski instalirati na ovom sustavu.",
    ),
    "hu": (
        "A frissítés archívuma érvénytelen.",
        "A frissítés helye nem írható.",
        "A frissítés aláírását nem sikerült ellenőrizni.",
        "Ez a frissítés ezen a rendszeren nem telepíthető automatikusan.",
    ),
    "it": (
        "L'archivio dell'aggiornamento non è valido.",
        "Impossibile scrivere nella posizione dell'aggiornamento.",
        "Impossibile verificare la firma dell'aggiornamento.",
        "Questo aggiornamento non può essere installato automaticamente su questo sistema.",
    ),
    "ja": (
        "アップデートのアーカイブが無効です。",
        "アップデートの保存先に書き込めません。",
        "アップデートの署名を検証できませんでした。",
        "このシステムではこのアップデートを自動でインストールできません。",
    ),
    "ko": (
        "업데이트 아카이브가 올바르지 않습니다.",
        "업데이트 위치에 쓸 수 없습니다.",
        "업데이트 서명을 확인할 수 없습니다.",
        "이 시스템에서는 이 업데이트를 자동으로 설치할 수 없습니다.",
    ),
    "nb": (
        "Oppdateringsarkivet er ugyldig.",
        "Kan ikke skrive til plasseringen for oppdateringen.",
        "Signaturen til oppdateringen kunne ikke bekreftes.",
        "Denne oppdateringen kan ikke installeres automatisk på dette systemet.",
    ),
    "nl": (
        "Het update-archief is ongeldig.",
        "Er kan niet worden geschreven naar de locatie van de update.",
        "De handtekening van de update kon niet worden geverifieerd.",
        "Deze update kan op dit systeem niet automatisch worden geïnstalleerd.",
    ),
    "nn": (
        "Oppdateringsarkivet er ugyldig.",
        "Kan ikkje skrive til plasseringa for oppdateringa.",
        "Signaturen til oppdateringa kunne ikkje stadfestast.",
        "Denne oppdateringa kan ikkje installerast automatisk på dette systemet.",
    ),
    "pl": (
        "Archiwum aktualizacji jest nieprawidłowe.",
        "Nie można zapisywać w lokalizacji aktualizacji.",
        "Nie udało się zweryfikować podpisu aktualizacji.",
        "Tej aktualizacji nie można zainstalować automatycznie w tym systemie.",
    ),
    "pt": (
        "O arquivo da atualização não é válido.",
        "Não é possível escrever na localização da atualização.",
        "Não foi possível verificar a assinatura da atualização.",
        "Esta atualização não pode ser instalada automaticamente neste sistema.",
    ),
    "pt_BR": (
        "O arquivo da atualização não é válido.",
        "Não é possível gravar no local da atualização.",
        "Não foi possível verificar a assinatura da atualização.",
        "Esta atualização não pode ser instalada automaticamente neste sistema.",
    ),
    "ro": (
        "Arhiva actualizării nu este validă.",
        "Nu se poate scrie în locația actualizării.",
        "Semnătura actualizării nu a putut fi verificată.",
        "Această actualizare nu poate fi instalată automat pe acest sistem.",
    ),
    "ru": (
        "Архив обновления недействителен.",
        "Невозможно записать в расположение обновления.",
        "Не удалось проверить подпись обновления.",
        "Это обновление невозможно установить автоматически в этой системе.",
    ),
    "sk": (
        "Archív aktualizácie nie je platný.",
        "Do umiestnenia aktualizácie nie je možné zapisovať.",
        "Podpis aktualizácie sa nepodarilo overiť.",
        "Túto aktualizáciu nie je možné v tomto systéme nainštalovať automaticky.",
    ),
    "sl": (
        "Arhiv posodobitve ni veljaven.",
        "Na mesto posodobitve ni mogoče pisati.",
        "Podpisa posodobitve ni bilo mogoče preveriti.",
        "Te posodobitve v tem sistemu ni mogoče samodejno namestiti.",
    ),
    "sr": (
        "Архива ажурирања није исправна.",
        "У локацију ажурирања није могуће уписивати.",
        "Потпис ажурирања није могуће проверити.",
        "Ово ажурирање није могуће аутоматски инсталирати на овом систему.",
    ),
    "tr": (
        "Güncelleme arşivi geçerli değil.",
        "Güncelleme konumuna yazılamıyor.",
        "Güncellemenin imzası doğrulanamadı.",
        "Bu güncelleme bu sistemde otomatik olarak yüklenemez.",
    ),
    "uk": (
        "Архів оновлення недійсний.",
        "Неможливо записати в розташування оновлення.",
        "Не вдалося перевірити підпис оновлення.",
        "Це оновлення неможливо встановити автоматично в цій системі.",
    ),
    "zh_CN": (
        "更新压缩包无效。",
        "无法写入更新所在位置。",
        "无法验证更新的签名。",
        "无法在此系统上自动安装此更新。",
    ),
    "zh_TW": (
        "更新封存檔無效。",
        "無法寫入更新所在位置。",
        "無法驗證更新的簽章。",
        "無法在此系統上自動安裝此更新。",
    ),
}


# Messages of the Linux update dialog (#434), in the same per-catalog layout.
DIALOG_MSGIDS = (
    "Automatic updates are not available for this installation.",
    "Download and Update",
    "Open Download Page",
    "The update could not be verified and was not installed. It may have been tampered with. You can "
    "download it from the download page instead.",
    "Update ATBCmder with your AUR helper, for example %s or %s.",
    "Update ATBCmder with your system's package manager.",
    "Update Not Verified",
)

DIALOG_ROWS: dict[str, tuple[str, ...]] = {
    "ar": (
        "التحديثات التلقائية غير متاحة لهذا التثبيت.",
        "تنزيل وتحديث",
        "فتح صفحة التنزيل",
        "تعذّر التحقق من التحديث ولم يتم تثبيته. ربما تم العبث به. يمكنك تنزيله من صفحة التنزيل بدلاً من ذلك.",
        "حدّث ATBCmder باستخدام مساعد AUR، على سبيل المثال %s أو %s.",
        "حدّث ATBCmder باستخدام مدير الحزم في نظامك.",
        "لم يتم التحقق من التحديث",
    ),
    "be": (
        "Аўтаматычныя абнаўленні недаступныя для гэтай усталёўкі.",
        "Спампаваць і абнавіць",
        "Адкрыць старонку спампоўкі",
        "Не ўдалося праверыць абнаўленне, і яно не было ўсталявана. Магчыма, яго падрабілі. Вы можаце спампаваць яго са старонкі спампоўкі.",
        "Абнаўляйце ATBCmder з дапамогай памочніка AUR, напрыклад %s або %s.",
        "Абнаўляйце ATBCmder праз мэнэджар пакетаў вашай сістэмы.",
        "Абнаўленне не праверана",
    ),
    "bg": (
        "Автоматичните актуализации не са налични за тази инсталация.",
        "Изтегляне и актуализиране",
        "Отваряне на страницата за изтегляне",
        "Актуализацията не можа да бъде проверена и не беше инсталирана. Възможно е да е била подправена. Можете да я изтеглите от страницата за изтегляне.",
        "Актуализирайте ATBCmder с вашия AUR помощник, например %s или %s.",
        "Актуализирайте ATBCmder с мениджъра на пакети на системата.",
        "Актуализацията не е проверена",
    ),
    "ca": (
        "Les actualitzacions automàtiques no estan disponibles per a aquesta instal·lació.",
        "Baixa i actualitza",
        "Obre la pàgina de baixada",
        "No s'ha pogut verificar l'actualització i no s'ha instal·lat. Pot haver estat manipulada. Podeu baixar-la des de la pàgina de baixada.",
        "Actualitzeu ATBCmder amb el vostre assistent d'AUR, per exemple %s o %s.",
        "Actualitzeu ATBCmder amb el gestor de paquets del sistema.",
        "Actualització no verificada",
    ),
    "cs": (
        "Automatické aktualizace nejsou pro tuto instalaci k dispozici.",
        "Stáhnout a aktualizovat",
        "Otevřít stránku ke stažení",
        "Aktualizaci se nepodařilo ověřit a nebyla nainstalována. Mohla být pozměněna. Můžete ji místo toho stáhnout ze stránky ke stažení.",
        "Aktualizujte ATBCmder pomocí svého pomocníka AUR, například %s nebo %s.",
        "Aktualizujte ATBCmder pomocí správce balíčků vašeho systému.",
        "Aktualizace nebyla ověřena",
    ),
    "da": (
        "Automatiske opdateringer er ikke tilgængelige for denne installation.",
        "Hent og opdater",
        "Åbn downloadsiden",
        "Opdateringen kunne ikke bekræftes og blev ikke installeret. Den kan være blevet manipuleret. Du kan i stedet hente den fra downloadsiden.",
        "Opdater ATBCmder med din AUR-hjælper, for eksempel %s eller %s.",
        "Opdater ATBCmder med dit systems pakkehåndtering.",
        "Opdateringen er ikke bekræftet",
    ),
    "de": (
        "Automatische Updates sind für diese Installation nicht verfügbar.",
        "Herunterladen und aktualisieren",
        "Download-Seite öffnen",
        "Das Update konnte nicht überprüft werden und wurde nicht installiert. Es wurde möglicherweise manipuliert. Sie können es stattdessen von der Download-Seite herunterladen.",
        "Aktualisieren Sie ATBCmder mit Ihrem AUR-Helfer, zum Beispiel %s oder %s.",
        "Aktualisieren Sie ATBCmder mit der Paketverwaltung Ihres Systems.",
        "Update nicht überprüft",
    ),
    "el": (
        "Οι αυτόματες ενημερώσεις δεν είναι διαθέσιμες για αυτή την εγκατάσταση.",
        "Λήψη και ενημέρωση",
        "Άνοιγμα σελίδας λήψης",
        "Δεν ήταν δυνατή η επαλήθευση της ενημέρωσης και δεν εγκαταστάθηκε. Μπορεί να έχει αλλοιωθεί. Μπορείτε να τη λάβετε από τη σελίδα λήψης.",
        "Ενημερώστε το ATBCmder με τον βοηθό AUR, για παράδειγμα %s ή %s.",
        "Ενημερώστε το ATBCmder με τη διαχείριση πακέτων του συστήματός σας.",
        "Η ενημέρωση δεν επαληθεύτηκε",
    ),
    "es": (
        "Las actualizaciones automáticas no están disponibles para esta instalación.",
        "Descargar y actualizar",
        "Abrir página de descarga",
        "No se pudo verificar la actualización y no se instaló. Es posible que haya sido manipulada. Puede descargarla desde la página de descarga.",
        "Actualice ATBCmder con su asistente de AUR, por ejemplo %s o %s.",
        "Actualice ATBCmder con el gestor de paquetes de su sistema.",
        "Actualización no verificada",
    ),
    "fr": (
        "Les mises à jour automatiques ne sont pas disponibles pour cette installation.",
        "Télécharger et mettre à jour",
        "Ouvrir la page de téléchargement",
        "La mise à jour n'a pas pu être vérifiée et n'a pas été installée. Elle a peut-être été altérée. Vous pouvez la télécharger depuis la page de téléchargement.",
        "Mettez à jour ATBCmder avec votre assistant AUR, par exemple %s ou %s.",
        "Mettez à jour ATBCmder avec le gestionnaire de paquets de votre système.",
        "Mise à jour non vérifiée",
    ),
    "hr": (
        "Automatska ažuriranja nisu dostupna za ovu instalaciju.",
        "Preuzmi i ažuriraj",
        "Otvori stranicu za preuzimanje",
        "Ažuriranje nije moguće provjeriti pa nije instalirano. Možda je izmijenjeno. Umjesto toga ga možete preuzeti sa stranice za preuzimanje.",
        "Ažurirajte ATBCmder pomoću svog AUR pomoćnika, na primjer %s ili %s.",
        "Ažurirajte ATBCmder pomoću upravitelja paketa svog sustava.",
        "Ažuriranje nije provjereno",
    ),
    "hu": (
        "Ennél a telepítésnél nem érhetők el automatikus frissítések.",
        "Letöltés és frissítés",
        "Letöltési oldal megnyitása",
        "A frissítést nem sikerült ellenőrizni, ezért nem lett telepítve. Lehet, hogy módosították. Helyette letöltheti a letöltési oldalról.",
        "Frissítse az ATBCmdert az AUR-segédjével, például ezzel: %s vagy %s.",
        "Frissítse az ATBCmdert a rendszer csomagkezelőjével.",
        "A frissítés nincs ellenőrizve",
    ),
    "it": (
        "Gli aggiornamenti automatici non sono disponibili per questa installazione.",
        "Scarica e aggiorna",
        "Apri la pagina di download",
        "Non è stato possibile verificare l'aggiornamento, che non è stato installato. Potrebbe essere stato manomesso. Puoi scaricarlo dalla pagina di download.",
        "Aggiorna ATBCmder con il tuo helper AUR, ad esempio %s o %s.",
        "Aggiorna ATBCmder con il gestore di pacchetti del sistema.",
        "Aggiornamento non verificato",
    ),
    "ja": (
        "このインストールでは自動アップデートを利用できません。",
        "ダウンロードしてアップデート",
        "ダウンロードページを開く",
        "アップデートを検証できなかったため、インストールしませんでした。改ざんされている可能性があります。代わりにダウンロードページから入手できます。",
        "AUR ヘルパーで ATBCmder をアップデートしてください（例: %s または %s）。",
        "システムのパッケージマネージャーで ATBCmder をアップデートしてください。",
        "アップデートを検証できません",
    ),
    "ko": (
        "이 설치에서는 자동 업데이트를 사용할 수 없습니다.",
        "다운로드 및 업데이트",
        "다운로드 페이지 열기",
        "업데이트를 확인할 수 없어 설치하지 않았습니다. 변조되었을 수 있습니다. 대신 다운로드 페이지에서 받을 수 있습니다.",
        "AUR 도우미로 ATBCmder를 업데이트하세요(예: %s 또는 %s).",
        "시스템의 패키지 관리자로 ATBCmder를 업데이트하세요.",
        "업데이트가 확인되지 않음",
    ),
    "nb": (
        "Automatiske oppdateringer er ikke tilgjengelige for denne installasjonen.",
        "Last ned og oppdater",
        "Åpne nedlastingssiden",
        "Oppdateringen kunne ikke bekreftes og ble ikke installert. Den kan ha blitt tuklet med. Du kan laste den ned fra nedlastingssiden i stedet.",
        "Oppdater ATBCmder med AUR-hjelperen din, for eksempel %s eller %s.",
        "Oppdater ATBCmder med pakkebehandleren i systemet ditt.",
        "Oppdateringen er ikke bekreftet",
    ),
    "nl": (
        "Automatische updates zijn niet beschikbaar voor deze installatie.",
        "Downloaden en bijwerken",
        "Downloadpagina openen",
        "De update kon niet worden geverifieerd en is niet geïnstalleerd. Er is mogelijk mee geknoeid. U kunt hem in plaats daarvan downloaden van de downloadpagina.",
        "Werk ATBCmder bij met uw AUR-helper, bijvoorbeeld %s of %s.",
        "Werk ATBCmder bij met het pakketbeheer van uw systeem.",
        "Update niet geverifieerd",
    ),
    "nn": (
        "Automatiske oppdateringar er ikkje tilgjengelege for denne installasjonen.",
        "Last ned og oppdater",
        "Opne nedlastingssida",
        "Oppdateringa kunne ikkje stadfestast og vart ikkje installert. Ho kan ha vorte tukla med. Du kan laste ho ned frå nedlastingssida i staden.",
        "Oppdater ATBCmder med AUR-hjelparen din, til dømes %s eller %s.",
        "Oppdater ATBCmder med pakkehandsamaren i systemet ditt.",
        "Oppdateringa er ikkje stadfesta",
    ),
    "pl": (
        "Automatyczne aktualizacje nie są dostępne dla tej instalacji.",
        "Pobierz i zaktualizuj",
        "Otwórz stronę pobierania",
        "Nie udało się zweryfikować aktualizacji i nie została zainstalowana. Mogła zostać zmodyfikowana. Zamiast tego możesz pobrać ją ze strony pobierania.",
        "Zaktualizuj ATBCmder za pomocą pomocnika AUR, na przykład %s lub %s.",
        "Zaktualizuj ATBCmder za pomocą menedżera pakietów systemu.",
        "Aktualizacja nie została zweryfikowana",
    ),
    "pt": (
        "As atualizações automáticas não estão disponíveis para esta instalação.",
        "Transferir e atualizar",
        "Abrir página de transferência",
        "Não foi possível verificar a atualização e esta não foi instalada. Pode ter sido adulterada. Em vez disso, pode transferi-la a partir da página de transferência.",
        "Atualize o ATBCmder com o seu assistente AUR, por exemplo %s ou %s.",
        "Atualize o ATBCmder com o gestor de pacotes do sistema.",
        "Atualização não verificada",
    ),
    "pt_BR": (
        "As atualizações automáticas não estão disponíveis para esta instalação.",
        "Baixar e atualizar",
        "Abrir página de download",
        "Não foi possível verificar a atualização e ela não foi instalada. Ela pode ter sido adulterada. Você pode baixá-la na página de download.",
        "Atualize o ATBCmder com seu assistente AUR, por exemplo %s ou %s.",
        "Atualize o ATBCmder com o gerenciador de pacotes do sistema.",
        "Atualização não verificada",
    ),
    "ro": (
        "Actualizările automate nu sunt disponibile pentru această instalare.",
        "Descarcă și actualizează",
        "Deschide pagina de descărcare",
        "Actualizarea nu a putut fi verificată și nu a fost instalată. Este posibil să fi fost modificată. O puteți descărca în schimb de pe pagina de descărcare.",
        "Actualizați ATBCmder cu asistentul AUR, de exemplu %s sau %s.",
        "Actualizați ATBCmder cu managerul de pachete al sistemului.",
        "Actualizare neverificată",
    ),
    "ru": (
        "Автоматические обновления недоступны для этой установки.",
        "Загрузить и обновить",
        "Открыть страницу загрузки",
        "Не удалось проверить обновление, поэтому оно не установлено. Возможно, оно было подделано. Вместо этого вы можете скачать его со страницы загрузки.",
        "Обновляйте ATBCmder с помощью помощника AUR, например %s или %s.",
        "Обновляйте ATBCmder с помощью менеджера пакетов вашей системы.",
        "Обновление не проверено",
    ),
    "sk": (
        "Automatické aktualizácie nie sú pre túto inštaláciu k dispozícii.",
        "Stiahnuť a aktualizovať",
        "Otvoriť stránku na stiahnutie",
        "Aktualizáciu sa nepodarilo overiť a nebola nainštalovaná. Mohla byť pozmenená. Namiesto toho si ju môžete stiahnuť zo stránky na stiahnutie.",
        "Aktualizujte ATBCmder pomocou svojho pomocníka AUR, napríklad %s alebo %s.",
        "Aktualizujte ATBCmder pomocou správcu balíkov vášho systému.",
        "Aktualizácia nie je overená",
    ),
    "sl": (
        "Samodejne posodobitve za to namestitev niso na voljo.",
        "Prenesi in posodobi",
        "Odpri stran za prenos",
        "Posodobitve ni bilo mogoče preveriti, zato ni bila nameščena. Morda je bila spremenjena. Namesto tega jo lahko prenesete s strani za prenos.",
        "Posodobite ATBCmder s svojim pomočnikom AUR, na primer %s ali %s.",
        "Posodobite ATBCmder z upraviteljem paketov svojega sistema.",
        "Posodobitev ni preverjena",
    ),
    "sr": (
        "Аутоматска ажурирања нису доступна за ову инсталацију.",
        "Преузми и ажурирај",
        "Отвори страницу за преузимање",
        "Ажурирање није могуће проверити, па није инсталирано. Можда је измењено. Уместо тога га можете преузети са странице за преузимање.",
        "Ажурирајте ATBCmder помоћу свог AUR помоћника, на пример %s или %s.",
        "Ажурирајте ATBCmder помоћу менаџера пакета свог система.",
        "Ажурирање није проверено",
    ),
    "tr": (
        "Bu kurulum için otomatik güncellemeler kullanılamıyor.",
        "İndir ve güncelle",
        "İndirme sayfasını aç",
        "Güncelleme doğrulanamadı ve yüklenmedi. Üzerinde oynanmış olabilir. Bunun yerine indirme sayfasından indirebilirsiniz.",
        "ATBCmder'ı AUR yardımcınızla güncelleyin, örneğin %s veya %s.",
        "ATBCmder'ı sisteminizin paket yöneticisiyle güncelleyin.",
        "Güncelleme doğrulanmadı",
    ),
    "uk": (
        "Автоматичні оновлення недоступні для цього встановлення.",
        "Завантажити й оновити",
        "Відкрити сторінку завантаження",
        "Не вдалося перевірити оновлення, тому його не встановлено. Можливо, його було підроблено. Натомість ви можете завантажити його зі сторінки завантаження.",
        "Оновлюйте ATBCmder за допомогою помічника AUR, наприклад %s або %s.",
        "Оновлюйте ATBCmder за допомогою менеджера пакунків вашої системи.",
        "Оновлення не перевірено",
    ),
    "zh_CN": (
        "此安装方式不支持自动更新。",
        "下载并更新",
        "打开下载页面",
        "无法验证此更新，因此未安装。它可能已被篡改。你可以改从下载页面获取。",
        "请使用 AUR 助手更新 ATBCmder，例如 %s 或 %s。",
        "请使用系统的软件包管理器更新 ATBCmder。",
        "更新未通过验证",
    ),
    "zh_TW": (
        "此安裝方式不支援自動更新。",
        "下載並更新",
        "開啟下載頁面",
        "無法驗證此更新，因此未安裝。它可能已遭竄改。你可以改從下載頁面取得。",
        "請使用 AUR 輔助工具更新 ATBCmder，例如 %s 或 %s。",
        "請使用系統的套件管理員更新 ATBCmder。",
        "更新未通過驗證",
    ),
}


def _rows_with_latin_serbian() -> dict[str, tuple[str, ...]]:
    from scripts.sr_latin import to_latin

    rows = {language: ROWS[language] + DIALOG_ROWS[language] for language in ROWS}
    rows["sr@latin"] = tuple(to_latin(text) for text in rows["sr"])
    return rows


def messages_for(language: str) -> dict[str, str]:
    return dict(zip(MSGIDS + DIALOG_MSGIDS, _rows_with_latin_serbian()[language], strict=True))


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    for language in _rows_with_latin_serbian():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")
        messages = messages_for(language)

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
