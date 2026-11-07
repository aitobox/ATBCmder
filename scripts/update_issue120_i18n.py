#!/usr/bin/env python3
"""Add issue #120 credential-hardening strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
from scripts.update_issue129_i18n import _upsert

IDS = [
    "The backup file uses an unsupported encryption strength setting and cannot be imported.",
    "Exporting credentials without a password requires explicit confirmation.",
    "State parameter did not match.",
]

TRANSLATIONS: dict[str, tuple[str, str, str]] = {
    'ar': ('يستخدم ملف النسخة الاحتياطية إعداد قوة تشفير غير مدعوم، ولا يمكن استيراده.', 'يتطلب تصدير بيانات الاعتماد بدون كلمة مرور تأكيدًا صريحًا.', 'معلمة الحالة (state) غير مطابقة.'),
    'be': ('Файл рэзервовай копіі выкарыстоўвае непадтрыманы ўзровень шыфравання, і яго немагчыма імпартаваць.', 'Для экспарту ўліковых даных без пароля патрэбна яўнае пацвярджэнне.', 'Параметр state не супадае.'),
    'bg': ('Архивният файл използва неподдържана настройка за сила на шифроването и не може да бъде импортиран.', 'Експортирането на идентификационни данни без парола изисква изрично потвърждение.', 'Параметърът state не съвпада.'),
    'ca': ("El fitxer de còpia de seguretat utilitza un nivell de xifratge no compatible i no es pot importar.", 'Per exportar les credencials sense contrasenya cal una confirmació explícita.', 'El paràmetre state no coincideix.'),
    'cs': ('Záložní soubor používá nepodporované nastavení síly šifrování a nelze jej importovat.', 'Export přihlašovacích údajů bez hesla vyžaduje výslovné potvrzení.', 'Parametr state se neshoduje.'),
    'da': ('Sikkerhedskopien bruger en ikke-understøttet indstilling for krypteringsstyrke og kan ikke importeres.', 'Eksport af legitimationsoplysninger uden adgangskode kræver udtrykkelig bekræftelse.', 'State-parameteren stemmer ikke overens.'),
    'de': ('Die Sicherungsdatei verwendet eine nicht unterstützte Verschlüsselungsstärke und kann nicht importiert werden.', 'Das Exportieren von Zugangsdaten ohne Passwort erfordert eine ausdrückliche Bestätigung.', 'Der state-Parameter stimmt nicht überein.'),
    'el': ('Το αρχείο αντιγράφου ασφαλείας χρησιμοποιεί μη υποστηριζόμενη ρύθμιση ισχύος κρυπτογράφησης και δεν μπορεί να εισαχθεί.', 'Η εξαγωγή διαπιστευτηρίων χωρίς κωδικό πρόσβασης απαιτεί ρητή επιβεβαίωση.', 'Η παράμετρος state δεν ταιριάζει.'),
    'es': ('El archivo de copia de seguridad usa un nivel de cifrado no compatible y no se puede importar.', 'Exportar las credenciales sin contraseña requiere una confirmación explícita.', 'El parámetro state no coincide.'),
    'fr': ("Le fichier de sauvegarde utilise un niveau de chiffrement non pris en charge et ne peut pas être importé.", "L'exportation des identifiants sans mot de passe nécessite une confirmation explicite.", 'Le paramètre state ne correspond pas.'),
    'hr': ('Datoteka sigurnosne kopije koristi nepodržanu postavku jačine šifriranja i ne može se uvesti.', 'Izvoz vjerodajnica bez lozinke zahtijeva izričitu potvrdu.', 'Parametar state se ne podudara.'),
    'hu': ('A biztonsági mentés nem támogatott titkosítási erősséget használ, ezért nem importálható.', 'A hitelesítő adatok jelszó nélküli exportálásához kifejezett megerősítés szükséges.', 'A state paraméter nem egyezik.'),
    'it': ('Il file di backup usa un livello di cifratura non supportato e non può essere importato.', "L'esportazione delle credenziali senza password richiede una conferma esplicita.", 'Il parametro state non corrisponde.'),
    'ja': ('このバックアップファイルはサポートされていない暗号化強度の設定を使用しているため、インポートできません。', 'パスワードなしで認証情報をエクスポートするには、明示的な確認が必要です。', 'state パラメーターが一致しません。'),
    'ko': ('백업 파일이 지원되지 않는 암호화 강도 설정을 사용하므로 가져올 수 없습니다.', '암호 없이 자격 증명을 내보내려면 명시적인 확인이 필요합니다.', 'state 매개변수가 일치하지 않습니다.'),
    'nb': ('Sikkerhetskopien bruker en krypteringsstyrke som ikke støttes, og kan ikke importeres.', 'Eksport av påloggingsinformasjon uten passord krever uttrykkelig bekreftelse.', 'State-parameteren samsvarer ikke.'),
    'nl': ('Het back-upbestand gebruikt een niet-ondersteunde versleutelingssterkte en kan niet worden geïmporteerd.', 'Het exporteren van inloggegevens zonder wachtwoord vereist een uitdrukkelijke bevestiging.', 'De state-parameter komt niet overeen.'),
    'nn': ('Tryggleikskopien brukar ei krypteringsstyrke som ikkje er støtta, og kan ikkje importerast.', 'Eksport av påloggingsinformasjon utan passord krev uttrykkeleg stadfesting.', 'State-parameteren samsvarar ikkje.'),
    'pl': ('Plik kopii zapasowej używa nieobsługiwanego ustawienia siły szyfrowania i nie można go zaimportować.', 'Eksport danych logowania bez hasła wymaga wyraźnego potwierdzenia.', 'Parametr state nie jest zgodny.'),
    'pt': ('O ficheiro de cópia de segurança utiliza uma definição de força de encriptação não suportada e não pode ser importado.', 'Exportar as credenciais sem palavra-passe requer uma confirmação explícita.', 'O parâmetro state não corresponde.'),
    'pt_BR': ('O arquivo de backup usa uma configuração de força de criptografia não suportada e não pode ser importado.', 'Exportar as credenciais sem senha requer uma confirmação explícita.', 'O parâmetro state não corresponde.'),
    'ro': ('Fișierul de backup folosește o setare de putere a criptării neacceptată și nu poate fi importat.', 'Exportul datelor de autentificare fără parolă necesită o confirmare explicită.', 'Parametrul state nu se potrivește.'),
    'ru': ('Файл резервной копии использует неподдерживаемый уровень шифрования и не может быть импортирован.', 'Для экспорта учётных данных без пароля требуется явное подтверждение.', 'Параметр state не совпадает.'),
    'sk': ('Záložný súbor používa nepodporované nastavenie sily šifrovania a nedá sa importovať.', 'Export prihlasovacích údajov bez hesla vyžaduje výslovné potvrdenie.', 'Parameter state sa nezhoduje.'),
    'sl': ('Datoteka varnostne kopije uporablja nepodprto nastavitev moči šifriranja in je ni mogoče uvoziti.', 'Izvoz poverilnic brez gesla zahteva izrecno potrditev.', 'Parameter state se ne ujema.'),
    'sr': ('Датотека резервне копије користи неподржано подешавање јачине шифровања и не може да се увезе.', 'Извоз акредитива без лозинке захтева изричиту потврду.', 'Параметар state се не поклапа.'),
    'sr@latin': ('Datoteka rezervne kopije koristi nepodržano podešavanje jačine šifrovanja i ne može da se uveze.', 'Izvoz akreditiva bez lozinke zahteva izričitu potvrdu.', 'Parametar state se ne poklapa.'),
    'tr': ('Yedek dosyası desteklenmeyen bir şifreleme gücü ayarı kullanıyor ve içe aktarılamıyor.', 'Kimlik bilgilerini parola olmadan dışa aktarmak açık onay gerektirir.', 'State parametresi eşleşmiyor.'),
    'uk': ('Файл резервної копії використовує непідтримуваний рівень шифрування, тому його неможливо імпортувати.', 'Для експорту облікових даних без пароля потрібне явне підтвердження.', 'Параметр state не збігається.'),
    'zh_CN': ('该备份文件使用了不受支持的加密强度设置，无法导入。', '不设密码导出凭据需要明确确认。', 'state 参数不匹配。'),
    'zh_TW': ('此備份檔使用了不受支援的加密強度設定，無法匯入。', '不設密碼匯出憑證需要明確確認。', 'state 參數不相符。'),
}


def main() -> None:
    locale_dir = Path("src/atbcmder/locale")
    print(f"[pot     ] added {_upsert(locale_dir / 'atbcmder.pot', [(i, '') for i in IDS])}")
    for lang, strs in sorted(TRANSLATIONS.items()):
        po_path = locale_dir / lang / "LC_MESSAGES" / "atbcmder.po"
        if not po_path.exists():
            print(f"[{lang:8}] missing, skipped")
            continue
        n = _upsert(po_path, list(zip(IDS, strs)))
        count = compile_po_to_mo(po_path, po_path.with_suffix(".mo"))
        print(f"[{lang:8}] updated {n}, compiled {count}")


if __name__ == "__main__":
    main()
