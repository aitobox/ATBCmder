#!/usr/bin/env python3
"""Add issue #119 keychain integrity messages to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "Keychain Error",
    "Saved passwords could not be read from the system keychain, so they were not changed to avoid erasing them. Unlock the keychain or allow access, then try again.",
    "Failed to save the password to the system keychain: %s",
    "Saved cloud sign-ins could not be read from the system keychain, so they were not changed to avoid erasing them. Unlock the keychain or allow access, then try again.",
]

TRANSLATIONS: dict[str, tuple[str, str, str, str]] = {
    'ar': ('خطأ في سلسلة المفاتيح',
           'تعذّرت قراءة كلمات المرور المحفوظة من سلسلة مفاتيح النظام، لذا لم تُعدَّل حتى لا تُمحى. افتح سلسلة المفاتيح أو اسمح بالوصول، ثم حاول مجددًا.',
           'تعذّر حفظ كلمة المرور في سلسلة مفاتيح النظام: %s',
           'تعذّرت قراءة تسجيلات الدخول السحابية المحفوظة من سلسلة مفاتيح النظام، لذا لم تُعدَّل حتى لا تُمحى. افتح سلسلة المفاتيح أو اسمح بالوصول، ثم حاول مجددًا.'),
    'be': ('Памылка сховішча ключоў',
           'Не ўдалося прачытаць захаваныя паролі з сістэмнага сховішча ключоў, таму яны не змяняліся, каб не страціць іх. Разблакуйце сховішча або дазвольце доступ і паспрабуйце зноў.',
           'Не ўдалося захаваць пароль у сістэмным сховішчы ключоў: %s',
           'Не ўдалося прачытаць захаваныя ўваходы ў воблака з сістэмнага сховішча ключоў, таму яны не змяняліся, каб не страціць іх. Разблакуйце сховішча або дазвольце доступ і паспрабуйце зноў.'),
    'bg': ('Грешка в ключодържателя',
           'Запазените пароли не можаха да бъдат прочетени от системния ключодържател, затова не бяха променени, за да не бъдат изтрити. Отключете ключодържателя или разрешете достъп и опитайте отново.',
           'Паролата не можа да бъде запазена в системния ключодържател: %s',
           'Запазените облачни вписвания не можаха да бъдат прочетени от системния ключодържател, затова не бяха променени, за да не бъдат изтрити. Отключете ключодържателя или разрешете достъп и опитайте отново.'),
    'ca': ('Error del clauer',
           "No s'han pogut llegir les contrasenyes desades del clauer del sistema, de manera que no s'han modificat per no esborrar-les. Desbloquegeu el clauer o permeteu-hi l'accés i torneu-ho a provar.",
           "No s'ha pogut desar la contrasenya al clauer del sistema: %s",
           "No s'han pogut llegir els inicis de sessió al núvol desats del clauer del sistema, de manera que no s'han modificat per no esborrar-los. Desbloquegeu el clauer o permeteu-hi l'accés i torneu-ho a provar."),
    'cs': ('Chyba klíčenky',
           'Uložená hesla nelze přečíst ze systémové klíčenky, proto nebyla změněna, aby nedošlo k jejich smazání. Odemkněte klíčenku nebo povolte přístup a zkuste to znovu.',
           'Heslo se nepodařilo uložit do systémové klíčenky: %s',
           'Uložená cloudová přihlášení nelze přečíst ze systémové klíčenky, proto nebyla změněna, aby nedošlo k jejich smazání. Odemkněte klíčenku nebo povolte přístup a zkuste to znovu.'),
    'da': ('Nøgleringsfejl',
           'Gemte adgangskoder kunne ikke læses fra systemets nøglering, så de blev ikke ændret for ikke at slette dem. Lås nøgleringen op eller giv adgang, og prøv igen.',
           'Adgangskoden kunne ikke gemmes i systemets nøglering: %s',
           'Gemte cloud-logins kunne ikke læses fra systemets nøglering, så de blev ikke ændret for ikke at slette dem. Lås nøgleringen op eller giv adgang, og prøv igen.'),
    'de': ('Schlüsselbundfehler',
           'Gespeicherte Passwörter konnten nicht aus dem System-Schlüsselbund gelesen werden. Sie wurden daher nicht geändert, damit sie nicht gelöscht werden. Entsperren Sie den Schlüsselbund oder erlauben Sie den Zugriff und versuchen Sie es erneut.',
           'Das Passwort konnte nicht im System-Schlüsselbund gespeichert werden: %s',
           'Gespeicherte Cloud-Anmeldungen konnten nicht aus dem System-Schlüsselbund gelesen werden. Sie wurden daher nicht geändert, damit sie nicht gelöscht werden. Entsperren Sie den Schlüsselbund oder erlauben Sie den Zugriff und versuchen Sie es erneut.'),
    'el': ('Σφάλμα κλειδοθήκης',
           'Δεν ήταν δυνατή η ανάγνωση των αποθηκευμένων κωδικών από την κλειδοθήκη του συστήματος, γι’ αυτό δεν τροποποιήθηκαν ώστε να μη διαγραφούν. Ξεκλειδώστε την κλειδοθήκη ή επιτρέψτε την πρόσβαση και δοκιμάστε ξανά.',
           'Δεν ήταν δυνατή η αποθήκευση του κωδικού στην κλειδοθήκη του συστήματος: %s',
           'Δεν ήταν δυνατή η ανάγνωση των αποθηκευμένων συνδέσεων cloud από την κλειδοθήκη του συστήματος, γι’ αυτό δεν τροποποιήθηκαν ώστε να μη διαγραφούν. Ξεκλειδώστε την κλειδοθήκη ή επιτρέψτε την πρόσβαση και δοκιμάστε ξανά.'),
    'es': ('Error del llavero',
           'No se pudieron leer las contraseñas guardadas del llavero del sistema, así que no se modificaron para no borrarlas. Desbloquee el llavero o permita el acceso e inténtelo de nuevo.',
           'No se pudo guardar la contraseña en el llavero del sistema: %s',
           'No se pudieron leer los inicios de sesión en la nube guardados del llavero del sistema, así que no se modificaron para no borrarlos. Desbloquee el llavero o permita el acceso e inténtelo de nuevo.'),
    'fr': ('Erreur du trousseau',
           "Impossible de lire les mots de passe enregistrés dans le trousseau du système ; ils n'ont donc pas été modifiés afin de ne pas les effacer. Déverrouillez le trousseau ou autorisez l'accès, puis réessayez.",
           "Impossible d'enregistrer le mot de passe dans le trousseau du système : %s",
           "Impossible de lire les connexions cloud enregistrées dans le trousseau du système ; elles n'ont donc pas été modifiées afin de ne pas les effacer. Déverrouillez le trousseau ou autorisez l'accès, puis réessayez."),
    'hr': ('Pogreška privjeska ključeva',
           'Spremljene lozinke nije moguće pročitati iz sustavnog privjeska ključeva pa nisu mijenjane kako se ne bi izbrisale. Otključajte privjesak ili dopustite pristup pa pokušajte ponovno.',
           'Lozinku nije moguće spremiti u sustavni privjesak ključeva: %s',
           'Spremljene prijave u oblak nije moguće pročitati iz sustavnog privjeska ključeva pa nisu mijenjane kako se ne bi izbrisale. Otključajte privjesak ili dopustite pristup pa pokušajte ponovno.'),
    'hu': ('Kulcskarika-hiba',
           'A mentett jelszavakat nem sikerült beolvasni a rendszer kulcskarikájából, ezért nem módosultak, hogy ne törlődjenek. Oldja fel a kulcskarikát vagy engedélyezze a hozzáférést, majd próbálja újra.',
           'Nem sikerült menteni a jelszót a rendszer kulcskarikájába: %s',
           'A mentett felhőbejelentkezéseket nem sikerült beolvasni a rendszer kulcskarikájából, ezért nem módosultak, hogy ne törlődjenek. Oldja fel a kulcskarikát vagy engedélyezze a hozzáférést, majd próbálja újra.'),
    'it': ('Errore del portachiavi',
           "Impossibile leggere le password salvate dal portachiavi di sistema, quindi non sono state modificate per evitare di cancellarle. Sblocca il portachiavi o consenti l'accesso, quindi riprova.",
           'Impossibile salvare la password nel portachiavi di sistema: %s',
           "Impossibile leggere gli accessi cloud salvati dal portachiavi di sistema, quindi non sono stati modificati per evitare di cancellarli. Sblocca il portachiavi o consenti l'accesso, quindi riprova."),
    'ja': ('キーチェーンのエラー',
           'システムのキーチェーンから保存済みのパスワードを読み取れなかったため、消去を防ぐために変更していません。キーチェーンのロックを解除するかアクセスを許可してから、もう一度お試しください。',
           'システムのキーチェーンにパスワードを保存できませんでした: %s',
           'システムのキーチェーンから保存済みのクラウドのサインイン情報を読み取れなかったため、消去を防ぐために変更していません。キーチェーンのロックを解除するかアクセスを許可してから、もう一度お試しください。'),
    'ko': ('키체인 오류',
           '시스템 키체인에서 저장된 암호를 읽을 수 없어, 지워지지 않도록 변경하지 않았습니다. 키체인 잠금을 해제하거나 접근을 허용한 뒤 다시 시도하세요.',
           '시스템 키체인에 암호를 저장하지 못했습니다: %s',
           '시스템 키체인에서 저장된 클라우드 로그인 정보를 읽을 수 없어, 지워지지 않도록 변경하지 않았습니다. 키체인 잠금을 해제하거나 접근을 허용한 뒤 다시 시도하세요.'),
    'nb': ('Nøkkelringfeil',
           'Lagrede passord kunne ikke leses fra systemets nøkkelring, så de ble ikke endret for å unngå at de slettes. Lås opp nøkkelringen eller gi tilgang, og prøv igjen.',
           'Kunne ikke lagre passordet i systemets nøkkelring: %s',
           'Lagrede skypålogginger kunne ikke leses fra systemets nøkkelring, så de ble ikke endret for å unngå at de slettes. Lås opp nøkkelringen eller gi tilgang, og prøv igjen.'),
    'nl': ('Sleutelhangerfout',
           'Opgeslagen wachtwoorden konden niet uit de systeemsleutelhanger worden gelezen en zijn daarom niet gewijzigd, zodat ze niet worden gewist. Ontgrendel de sleutelhanger of sta toegang toe en probeer het opnieuw.',
           'Kan het wachtwoord niet in de systeemsleutelhanger opslaan: %s',
           'Opgeslagen cloudaanmeldingen konden niet uit de systeemsleutelhanger worden gelezen en zijn daarom niet gewijzigd, zodat ze niet worden gewist. Ontgrendel de sleutelhanger of sta toegang toe en probeer het opnieuw.'),
    'nn': ('Nøkkelringfeil',
           'Lagra passord kunne ikkje lesast frå nøkkelringen til systemet, så dei vart ikkje endra for å unngå at dei vert sletta. Lås opp nøkkelringen eller gje tilgang, og prøv igjen.',
           'Kunne ikkje lagre passordet i nøkkelringen til systemet: %s',
           'Lagra skypåloggingar kunne ikkje lesast frå nøkkelringen til systemet, så dei vart ikkje endra for å unngå at dei vert sletta. Lås opp nøkkelringen eller gje tilgang, og prøv igjen.'),
    'pl': ('Błąd pęku kluczy',
           'Nie udało się odczytać zapisanych haseł z systemowego pęku kluczy, dlatego nie zostały zmienione, aby ich nie usunąć. Odblokuj pęk kluczy lub zezwól na dostęp i spróbuj ponownie.',
           'Nie udało się zapisać hasła w systemowym pęku kluczy: %s',
           'Nie udało się odczytać zapisanych logowań do chmury z systemowego pęku kluczy, dlatego nie zostały zmienione, aby ich nie usunąć. Odblokuj pęk kluczy lub zezwól na dostęp i spróbuj ponownie.'),
    'pt': ('Erro do porta-chaves',
           'Não foi possível ler as palavras-passe guardadas do porta-chaves do sistema, por isso não foram alteradas para evitar apagá-las. Desbloqueie o porta-chaves ou permita o acesso e tente novamente.',
           'Não foi possível guardar a palavra-passe no porta-chaves do sistema: %s',
           'Não foi possível ler os inícios de sessão na nuvem guardados do porta-chaves do sistema, por isso não foram alterados para evitar apagá-los. Desbloqueie o porta-chaves ou permita o acesso e tente novamente.'),
    'pt_BR': ('Erro do chaveiro',
              'Não foi possível ler as senhas salvas do chaveiro do sistema, então elas não foram alteradas para evitar apagá-las. Desbloqueie o chaveiro ou permita o acesso e tente novamente.',
              'Não foi possível salvar a senha no chaveiro do sistema: %s',
              'Não foi possível ler os logins na nuvem salvos do chaveiro do sistema, então eles não foram alterados para evitar apagá-los. Desbloqueie o chaveiro ou permita o acesso e tente novamente.'),
    'ro': ('Eroare a portchei-ului',
           'Parolele salvate nu au putut fi citite din portcheiul sistemului, așa că nu au fost modificate, pentru a nu fi șterse. Deblocați portcheiul sau permiteți accesul, apoi încercați din nou.',
           'Parola nu a putut fi salvată în portcheiul sistemului: %s',
           'Autentificările cloud salvate nu au putut fi citite din portcheiul sistemului, așa că nu au fost modificate, pentru a nu fi șterse. Deblocați portcheiul sau permiteți accesul, apoi încercați din nou.'),
    'ru': ('Ошибка связки ключей',
           'Не удалось прочитать сохранённые пароли из системной связки ключей, поэтому они не изменялись, чтобы не стереть их. Разблокируйте связку ключей или разрешите доступ и повторите попытку.',
           'Не удалось сохранить пароль в системной связке ключей: %s',
           'Не удалось прочитать сохранённые входы в облако из системной связки ключей, поэтому они не изменялись, чтобы не стереть их. Разблокируйте связку ключей или разрешите доступ и повторите попытку.'),
    'sk': ('Chyba kľúčenky',
           'Uložené heslá sa nepodarilo prečítať zo systémovej kľúčenky, preto neboli zmenené, aby sa nevymazali. Odomknite kľúčenku alebo povoľte prístup a skúste to znova.',
           'Heslo sa nepodarilo uložiť do systémovej kľúčenky: %s',
           'Uložené cloudové prihlásenia sa nepodarilo prečítať zo systémovej kľúčenky, preto neboli zmenené, aby sa nevymazali. Odomknite kľúčenku alebo povoľte prístup a skúste to znova.'),
    'sl': ('Napaka obeska za ključe',
           'Shranjenih gesel ni bilo mogoče prebrati iz sistemskega obeska za ključe, zato niso bila spremenjena, da se ne bi izbrisala. Odklenite obesek ali dovolite dostop in poskusite znova.',
           'Gesla ni bilo mogoče shraniti v sistemski obesek za ključe: %s',
           'Shranjenih prijav v oblak ni bilo mogoče prebrati iz sistemskega obeska za ključe, zato niso bile spremenjene, da se ne bi izbrisale. Odklenite obesek ali dovolite dostop in poskusite znova.'),
    'sr': ('Грешка привеска кључева',
           'Сачуване лозинке није могуће прочитати из системског привеска кључева, па нису мењане да се не би обрисале. Откључајте привезак или дозволите приступ, па покушајте поново.',
           'Лозинку није могуће сачувати у системски привезак кључева: %s',
           'Сачуване пријаве у облак није могуће прочитати из системског привеска кључева, па нису мењане да се не би обрисале. Откључајте привезак или дозволите приступ, па покушајте поново.'),
    'sr@latin': ('Greška priveska ključeva',
                 'Sačuvane lozinke nije moguće pročitati iz sistemskog priveska ključeva, pa nisu menjane da se ne bi obrisale. Otključajte privezak ili dozvolite pristup, pa pokušajte ponovo.',
                 'Lozinku nije moguće sačuvati u sistemski privezak ključeva: %s',
                 'Sačuvane prijave u oblak nije moguće pročitati iz sistemskog priveska ključeva, pa nisu menjane da se ne bi obrisale. Otključajte privezak ili dozvolite pristup, pa pokušajte ponovo.'),
    'tr': ('Anahtar Zinciri Hatası',
           'Kayıtlı parolalar sistem anahtar zincirinden okunamadı; silinmemeleri için değiştirilmediler. Anahtar zincirinin kilidini açın veya erişime izin verin, ardından yeniden deneyin.',
           'Parola sistem anahtar zincirine kaydedilemedi: %s',
           'Kayıtlı bulut oturum açma bilgileri sistem anahtar zincirinden okunamadı; silinmemeleri için değiştirilmediler. Anahtar zincirinin kilidini açın veya erişime izin verin, ardından yeniden deneyin.'),
    'uk': ('Помилка в’язки ключів',
           'Не вдалося прочитати збережені паролі із системної в’язки ключів, тому їх не змінено, щоб не стерти. Розблокуйте в’язку ключів або дозвольте доступ і спробуйте ще раз.',
           'Не вдалося зберегти пароль у системній в’язці ключів: %s',
           'Не вдалося прочитати збережені входи до хмари із системної в’язки ключів, тому їх не змінено, щоб не стерти. Розблокуйте в’язку ключів або дозвольте доступ і спробуйте ще раз.'),
    'zh_CN': ('钥匙串错误',
              '无法从系统钥匙串读取已保存的密码，为避免将其清空，本次未作任何修改。请解锁钥匙串或允许访问后重试。',
              '无法将密码保存到系统钥匙串：%s',
              '无法从系统钥匙串读取已保存的云盘登录信息，为避免将其清空，本次未作任何修改。请解锁钥匙串或允许访问后重试。'),
    'zh_TW': ('鑰匙圈錯誤',
              '無法從系統鑰匙圈讀取已儲存的密碼，為避免將其清除，這次未做任何變更。請解鎖鑰匙圈或允許存取後再試一次。',
              '無法將密碼儲存到系統鑰匙圈：%s',
              '無法從系統鑰匙圈讀取已儲存的雲端登入資訊，為避免將其清除，這次未做任何變更。請解鎖鑰匙圈或允許存取後再試一次。'),
}

REF = "#: src/atbcmder/vfs/connection_manager.py"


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
