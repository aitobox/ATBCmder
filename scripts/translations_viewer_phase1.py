"""Curated translations for the F3/F4 viewer Phase 1 work (Epic #370) for every catalog.

Run ``python -m scripts.translations_viewer_phase1`` after ``scripts.sync_catalogs`` to
write these msgstrs into each ``.po`` file and recompile the ``.mo`` catalogs. Only empty
msgstrs are filled; existing translations are never overwritten.
"""
from __future__ import annotations

import re
from pathlib import Path

from scripts.translations_rar_support import _ENTRY_RE, _decode

# #371 — unified viewer chrome: Go menu and the [Rich Preview | Text | Hex] selector.
MSGIDS_371: tuple[str, ...] = (
    "&Go",
    "Preview (3)",
    "Switch back to the rich preview (3)",
)

ROWS_371: dict[str, tuple[str, ...]] = {
    "ar": ("ا&نتقال", "معاينة (3)", "العودة إلى المعاينة الغنية (3)"),
    "be": ("&Пераход", "Прагляд (3)", "Вярнуцца да багатага прагляду (3)"),
    "bg": ("&Отиди", "Преглед (3)", "Обратно към богатия преглед (3)"),
    "ca": ("&Vés", "Previsualització (3)", "Torna a la previsualització enriquida (3)"),
    "cs": ("&Přejít", "Náhled (3)", "Zpět na bohatý náhled (3)"),
    "da": ("&Gå", "Forhåndsvisning (3)", "Skift tilbage til den formaterede visning (3)"),
    "de": ("&Gehe zu", "Vorschau (3)", "Zurück zur formatierten Vorschau (3)"),
    "el": ("&Μετάβαση", "Προεπισκόπηση (3)", "Επιστροφή στην πλήρη προεπισκόπηση (3)"),
    "es": ("&Ir", "Vista previa (3)", "Volver a la vista previa enriquecida (3)"),
    "fr": ("&Aller", "Aperçu (3)", "Revenir à l’aperçu enrichi (3)"),
    "hr": ("&Idi", "Pregled (3)", "Vrati se na bogati pregled (3)"),
    "hu": ("&Ugrás", "Előnézet (3)", "Vissza a formázott előnézethez (3)"),
    "it": ("&Vai", "Anteprima (3)", "Torna all’anteprima formattata (3)"),
    "ja": ("移動(&G)", "プレビュー (3)", "リッチプレビューに戻す (3)"),
    "ko": ("이동(&G)", "미리 보기 (3)", "서식 있는 미리 보기로 돌아가기 (3)"),
    "nb": ("&Gå", "Forhåndsvisning (3)", "Bytt tilbake til den formaterte visningen (3)"),
    "nl": ("&Ga naar", "Voorbeeld (3)", "Terug naar het opgemaakte voorbeeld (3)"),
    "nn": ("&Gå", "Førehandsvising (3)", "Byt tilbake til den formaterte visinga (3)"),
    "pl": ("&Przejdź", "Podgląd (3)", "Wróć do sformatowanego podglądu (3)"),
    "pt": ("&Ir", "Pré-visualização (3)", "Voltar à pré-visualização formatada (3)"),
    "pt_BR": ("&Ir", "Visualização (3)", "Voltar à visualização formatada (3)"),
    "ro": ("&Salt", "Previzualizare (3)", "Revino la previzualizarea formatată (3)"),
    "ru": ("П&ереход", "Просмотр (3)", "Вернуться к полноценному просмотру (3)"),
    "sk": ("&Prejsť", "Náhľad (3)", "Späť na formátovaný náhľad (3)"),
    "sl": ("&Pojdi", "Predogled (3)", "Nazaj na oblikovani predogled (3)"),
    "sr": ("&Иди", "Преглед (3)", "Назад на форматирани преглед (3)"),
    "sr@latin": ("&Idi", "Pregled (3)", "Nazad na formatirani pregled (3)"),
    "tr": ("&Git", "Önizleme (3)", "Zengin önizlemeye geri dön (3)"),
    "uk": ("П&ерехід", "Перегляд (3)", "Повернутися до повноцінного перегляду (3)"),
    "zh_CN": ("前往(&G)", "预览 (3)", "切回富文本预览 (3)"),
    "zh_TW": ("前往(&G)", "預覽 (3)", "切回豐富預覽 (3)"),
}


# #373 — HTML/link security sandbox for Markdown, Email and Notebook.
MSGIDS_373: tuple[str, ...] = (
    "Open Local File?",
    "This document links to a file on your Mac:\n%s\n\nOpen it with its default application?",
    "Link Blocked",
    "For your safety this link was not opened:\n%s",
    "[Invalid image data]",
)

ROWS_373: dict[str, tuple[str, ...]] = {
    'ar': (
        'فتح ملف محلي؟',
        'يشير هذا المستند إلى ملف على جهاز Mac:\n%s\n\nهل تريد فتحه بالتطبيق الافتراضي؟',
        'تم حظر الرابط',
        'لم يُفتح هذا الرابط حفاظًا على أمانك:\n%s',
        '[بيانات صورة غير صالحة]',
    ),
    'be': (
        'Адкрыць лакальны файл?',
        'Гэты дакумент спасылаецца на файл на вашым Mac:\n%s\n\nАдкрыць яго ў праграме па змаўчанні?',
        'Спасылка заблакавана',
        'Дзеля вашай бяспекі гэтая спасылка не адкрыта:\n%s',
        '[Няслушныя даныя выявы]',
    ),
    'bg': (
        'Да се отвори ли локален файл?',
        'Този документ сочи към файл на вашия Mac:\n%s\n\nДа се отвори ли с програмата по подразбиране?',
        'Връзката е блокирана',
        'От съображения за сигурност тази връзка не беше отворена:\n%s',
        '[Невалидни данни за изображение]',
    ),
    'ca': (
        'Obrir un fitxer local?',
        'Aquest document enllaça a un fitxer del vostre Mac:\n%s\n\nVoleu obrir-lo amb l’aplicació predeterminada?',
        'Enllaç bloquejat',
        'Per seguretat, no s’ha obert aquest enllaç:\n%s',
        '[Dades d’imatge no vàlides]',
    ),
    'cs': (
        'Otevřít místní soubor?',
        'Tento dokument odkazuje na soubor ve vašem Macu:\n%s\n\nOtevřít jej ve výchozí aplikaci?',
        'Odkaz zablokován',
        'Z bezpečnostních důvodů nebyl tento odkaz otevřen:\n%s',
        '[Neplatná obrazová data]',
    ),
    'da': (
        'Åbn lokal fil?',
        'Dette dokument linker til en fil på din Mac:\n%s\n\nVil du åbne den med standardprogrammet?',
        'Link blokeret',
        'Af sikkerhedshensyn blev dette link ikke åbnet:\n%s',
        '[Ugyldige billeddata]',
    ),
    'de': (
        'Lokale Datei öffnen?',
        'Dieses Dokument verweist auf eine Datei auf deinem Mac:\n%s\n\nMit der Standard-App öffnen?',
        'Link blockiert',
        'Zu deiner Sicherheit wurde dieser Link nicht geöffnet:\n%s',
        '[Ungültige Bilddaten]',
    ),
    'el': (
        'Άνοιγμα τοπικού αρχείου;',
        'Αυτό το έγγραφο παραπέμπει σε αρχείο στο Mac σας:\n%s\n\nΝα ανοίξει με την προεπιλεγμένη εφαρμογή;',
        'Ο σύνδεσμος αποκλείστηκε',
        'Για την ασφάλειά σας αυτός ο σύνδεσμος δεν άνοιξε:\n%s',
        '[Μη έγκυρα δεδομένα εικόνας]',
    ),
    'es': (
        '¿Abrir archivo local?',
        'Este documento enlaza a un archivo de tu Mac:\n%s\n\n¿Abrirlo con la aplicación predeterminada?',
        'Enlace bloqueado',
        'Por tu seguridad, no se abrió este enlace:\n%s',
        '[Datos de imagen no válidos]',
    ),
    'fr': (
        'Ouvrir un fichier local ?',
        'Ce document renvoie vers un fichier de votre Mac :\n%s\n\nL’ouvrir avec l’application par défaut ?',
        'Lien bloqué',
        'Pour votre sécurité, ce lien n’a pas été ouvert :\n%s',
        '[Données d’image non valides]',
    ),
    'hr': (
        'Otvoriti lokalnu datoteku?',
        'Ovaj dokument povezuje na datoteku na vašem Macu:\n%s\n\nOtvoriti je zadanom aplikacijom?',
        'Poveznica blokirana',
        'Radi vaše sigurnosti ova poveznica nije otvorena:\n%s',
        '[Neispravni podaci slike]',
    ),
    'hu': (
        'Megnyitja a helyi fájlt?',
        'Ez a dokumentum egy Mac gépén lévő fájlra mutat:\n%s\n\nMegnyitja az alapértelmezett alkalmazással?',
        'Hivatkozás letiltva',
        'Biztonsága érdekében ez a hivatkozás nem nyílt meg:\n%s',
        '[Érvénytelen képadat]',
    ),
    'it': (
        'Aprire il file locale?',
        'Questo documento rimanda a un file sul tuo Mac:\n%s\n\nAprirlo con l’app predefinita?',
        'Link bloccato',
        'Per la tua sicurezza questo link non è stato aperto:\n%s',
        '[Dati immagine non validi]',
    ),
    'ja': (
        'ローカルファイルを開きますか？',
        'このドキュメントは Mac 上のファイルにリンクしています：\n%s\n\nデフォルトのアプリケーションで開きますか？',
        'リンクをブロックしました',
        '安全のため、このリンクは開きませんでした：\n%s',
        '[無効な画像データ]',
    ),
    'ko': (
        '로컬 파일을 여시겠습니까?',
        '이 문서는 Mac에 있는 파일에 연결되어 있습니다:\n%s\n\n기본 응용 프로그램으로 여시겠습니까?',
        '링크 차단됨',
        '보안을 위해 이 링크를 열지 않았습니다:\n%s',
        '[잘못된 이미지 데이터]',
    ),
    'nb': (
        'Åpne lokal fil?',
        'Dette dokumentet lenker til en fil på Mac-en din:\n%s\n\nVil du åpne den med standardprogrammet?',
        'Lenke blokkert',
        'Av sikkerhetshensyn ble denne lenken ikke åpnet:\n%s',
        '[Ugyldige bildedata]',
    ),
    'nl': (
        'Lokaal bestand openen?',
        'Dit document verwijst naar een bestand op je Mac:\n%s\n\nOpenen met de standaardapp?',
        'Link geblokkeerd',
        'Voor je veiligheid is deze link niet geopend:\n%s',
        '[Ongeldige afbeeldingsgegevens]',
    ),
    'nn': (
        'Opne lokal fil?',
        'Dette dokumentet lenkjer til ei fil på Mac-en din:\n%s\n\nVil du opne ho med standardprogrammet?',
        'Lenkje blokkert',
        'Av omsyn til tryggleiken vart ikkje denne lenkja opna:\n%s',
        '[Ugyldige biletdata]',
    ),
    'pl': (
        'Otworzyć plik lokalny?',
        'Ten dokument zawiera odnośnik do pliku na Twoim Macu:\n%s\n\nOtworzyć go w domyślnej aplikacji?',
        'Link zablokowany',
        'Ze względów bezpieczeństwa ten link nie został otwarty:\n%s',
        '[Nieprawidłowe dane obrazu]',
    ),
    'pt': (
        'Abrir ficheiro local?',
        'Este documento aponta para um ficheiro no seu Mac:\n%s\n\nAbri-lo com a aplicação predefinida?',
        'Ligação bloqueada',
        'Por segurança, esta ligação não foi aberta:\n%s',
        '[Dados de imagem inválidos]',
    ),
    'pt_BR': (
        'Abrir arquivo local?',
        'Este documento aponta para um arquivo no seu Mac:\n%s\n\nAbrir com o aplicativo padrão?',
        'Link bloqueado',
        'Para sua segurança, este link não foi aberto:\n%s',
        '[Dados de imagem inválidos]',
    ),
    'ro': (
        'Deschideți fișierul local?',
        'Acest document trimite la un fișier de pe Mac:\n%s\n\nÎl deschideți cu aplicația implicită?',
        'Link blocat',
        'Pentru siguranța dvs., acest link nu a fost deschis:\n%s',
        '[Date de imagine nevalide]',
    ),
    'ru': (
        'Открыть локальный файл?',
        'Этот документ ссылается на файл на вашем Mac:\n%s\n\nОткрыть его в программе по умолчанию?',
        'Ссылка заблокирована',
        'В целях безопасности эта ссылка не была открыта:\n%s',
        '[Недопустимые данные изображения]',
    ),
    'sk': (
        'Otvoriť miestny súbor?',
        'Tento dokument odkazuje na súbor vo vašom Macu:\n%s\n\nOtvoriť ho v predvolenej aplikácii?',
        'Odkaz zablokovaný',
        'Z bezpečnostných dôvodov sa tento odkaz neotvoril:\n%s',
        '[Neplatné obrazové údaje]',
    ),
    'sl': (
        'Odprem lokalno datoteko?',
        'Ta dokument se povezuje na datoteko v vašem Macu:\n%s\n\nJo odprem s privzeto aplikacijo?',
        'Povezava blokirana',
        'Zaradi vaše varnosti ta povezava ni bila odprta:\n%s',
        '[Neveljavni podatki slike]',
    ),
    'sr': (
        'Отворити локалну датотеку?',
        'Овај документ упућује на датотеку на вашем Mac рачунару:\n%s\n\nОтворити је подразумеваном апликацијом?',
        'Веза је блокирана',
        'Ради ваше безбедности ова веза није отворена:\n%s',
        '[Неисправни подаци слике]',
    ),
    "sr@latin": (
        'Otvoriti lokalnu datoteku?',
        'Ovaj dokument upućuje na datoteku na vašem Mac računaru:\n%s\n\nOtvoriti je podrazumevanom aplikacijom?',
        'Veza je blokirana',
        'Radi vaše bezbednosti ova veza nije otvorena:\n%s',
        '[Neispravni podaci slike]',
    ),
    'tr': (
        'Yerel dosya açılsın mı?',
        'Bu belge Mac’inizdeki bir dosyaya bağlantı veriyor:\n%s\n\nVarsayılan uygulamayla açılsın mı?',
        'Bağlantı engellendi',
        'Güvenliğiniz için bu bağlantı açılmadı:\n%s',
        '[Geçersiz görüntü verisi]',
    ),
    'uk': (
        'Відкрити локальний файл?',
        'Цей документ посилається на файл на вашому Mac:\n%s\n\nВідкрити його в програмі за замовчуванням?',
        'Посилання заблоковано',
        'З міркувань безпеки це посилання не відкрито:\n%s',
        '[Неприпустимі дані зображення]',
    ),
    'zh_CN': (
        '打开本地文件？',
        '此文档链接到你 Mac 上的文件：\n%s\n\n要用默认应用程序打开吗？',
        '链接已拦截',
        '为保障安全，未打开此链接：\n%s',
        '[图像数据无效]',
    ),
    'zh_TW': (
        '打開本機檔案？',
        '此文件連結到你 Mac 上的檔案：\n%s\n\n要用預設應用程式打開嗎？',
        '連結已封鎖',
        '為保障安全，未打開此連結：\n%s',
        '[影像資料無效]',
    ),
}


BATCHES: tuple[tuple[tuple[str, ...], dict[str, tuple[str, ...]]], ...] = (
    (MSGIDS_371, ROWS_371),
    (MSGIDS_373, ROWS_373),
)


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo."""
    from scripts.compile_mo import compile_po_to_mo

    languages = sorted({lang for _, rows in BATCHES for lang in rows})
    for language in languages:
        messages: dict[str, str] = {}
        for msgids, rows in BATCHES:
            if language in rows:
                messages.update(zip(msgids, rows[language], strict=True))
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")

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
