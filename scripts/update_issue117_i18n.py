#!/usr/bin/env python3
"""Add issue #117 SFTP host-key mismatch warning to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo

IDS = [
    "WARNING: the SSH host key for '{host}' does not match the key saved in "
    "~/.ssh/known_hosts (server offered {key_type} key {fp}). Someone may be "
    "intercepting the connection, so it was aborted. If the server key was "
    "changed on purpose, remove the old entry from known_hosts and reconnect.",
]

TRANSLATIONS: dict[str, tuple[str]] = {
    "ar": ("تحذير: مفتاح المضيف SSH للخادم '{host}' لا يطابق المفتاح المحفوظ في ~/.ssh/known_hosts (قدّم الخادم مفتاح {key_type} ‏{fp}). قد يكون هناك من يعترض الاتصال، لذا تم إيقافه. إذا تم تغيير مفتاح الخادم عن قصد، فاحذف الإدخال القديم من known_hosts ثم أعد الاتصال.",),
    "be": ("УВАГА: SSH-ключ вузла '{host}' не супадае з ключом, захаваным у ~/.ssh/known_hosts (сервер прапанаваў ключ {key_type} {fp}). Магчыма, хтосьці перахоплівае злучэнне, таму яно перарвана. Калі ключ сервера быў зменены наўмысна, выдаліце стары запіс з known_hosts і падключыцеся зноў.",),
    "bg": ("ВНИМАНИЕ: SSH ключът на хоста '{host}' не съвпада с ключа, записан в ~/.ssh/known_hosts (сървърът предложи ключ {key_type} {fp}). Възможно е някой да прихваща връзката, затова тя беше прекратена. Ако ключът на сървъра е сменен умишлено, премахнете стария запис от known_hosts и се свържете отново.",),
    "ca": ("ATENCIÓ: la clau d'amfitrió SSH de '{host}' no coincideix amb la desada a ~/.ssh/known_hosts (el servidor ha ofert la clau {key_type} {fp}). És possible que algú estigui interceptant la connexió, per això s'ha interromput. Si la clau del servidor s'ha canviat expressament, elimineu l'entrada antiga de known_hosts i torneu a connectar.",),
    "cs": ("VAROVÁNÍ: SSH klíč hostitele '{host}' neodpovídá klíči uloženému v ~/.ssh/known_hosts (server nabídl klíč {key_type} {fp}). Někdo možná odposlouchává spojení, proto bylo přerušeno. Pokud byl klíč serveru změněn záměrně, odstraňte starý záznam z known_hosts a připojte se znovu.",),
    "da": ("ADVARSEL: SSH-værtsnøglen for '{host}' svarer ikke til nøglen gemt i ~/.ssh/known_hosts (serveren tilbød {key_type}-nøglen {fp}). Nogen opsnapper måske forbindelsen, så den blev afbrudt. Hvis servernøglen er ændret med vilje, skal du fjerne den gamle post fra known_hosts og oprette forbindelse igen.",),
    "de": ("WARNUNG: Der SSH-Hostschlüssel für '{host}' stimmt nicht mit dem in ~/.ssh/known_hosts gespeicherten Schlüssel überein (Server bot {key_type}-Schlüssel {fp} an). Möglicherweise wird die Verbindung abgefangen, daher wurde sie abgebrochen. Wurde der Serverschlüssel absichtlich geändert, entfernen Sie den alten Eintrag aus known_hosts und verbinden Sie sich erneut.",),
    "el": ("ΠΡΟΕΙΔΟΠΟΙΗΣΗ: το κλειδί κεντρικού υπολογιστή SSH για το '{host}' δεν ταιριάζει με το κλειδί που είναι αποθηκευμένο στο ~/.ssh/known_hosts (ο διακομιστής πρόσφερε κλειδί {key_type} {fp}). Ίσως κάποιος υποκλέπτει τη σύνδεση, γι' αυτό διακόπηκε. Αν το κλειδί του διακομιστή άλλαξε σκόπιμα, αφαιρέστε την παλιά καταχώριση από το known_hosts και συνδεθείτε ξανά.",),
    "es": ("ADVERTENCIA: la clave de host SSH de '{host}' no coincide con la guardada en ~/.ssh/known_hosts (el servidor ofreció la clave {key_type} {fp}). Es posible que alguien esté interceptando la conexión, por lo que se ha interrumpido. Si la clave del servidor se cambió a propósito, elimine la entrada antigua de known_hosts y vuelva a conectarse.",),
    "fr": ("AVERTISSEMENT : la clé d'hôte SSH de '{host}' ne correspond pas à celle enregistrée dans ~/.ssh/known_hosts (le serveur a présenté la clé {key_type} {fp}). Quelqu'un intercepte peut-être la connexion ; elle a donc été interrompue. Si la clé du serveur a été changée volontairement, supprimez l'ancienne entrée de known_hosts puis reconnectez-vous.",),
    "hr": ("UPOZORENJE: SSH ključ poslužitelja '{host}' ne odgovara ključu spremljenom u ~/.ssh/known_hosts (poslužitelj je ponudio ključ {key_type} {fp}). Netko možda presreće vezu pa je prekinuta. Ako je ključ poslužitelja namjerno promijenjen, uklonite stari unos iz known_hosts i ponovno se povežite.",),
    "hu": ("FIGYELEM: a(z) '{host}' SSH-gazdagépkulcsa nem egyezik a ~/.ssh/known_hosts fájlban mentett kulccsal (a kiszolgáló {key_type} kulcsot kínált: {fp}). Lehet, hogy valaki lehallgatja a kapcsolatot, ezért megszakadt. Ha a kiszolgáló kulcsát szándékosan cserélték, törölje a régi bejegyzést a known_hosts fájlból, és csatlakozzon újra.",),
    "it": ("ATTENZIONE: la chiave host SSH di '{host}' non corrisponde a quella salvata in ~/.ssh/known_hosts (il server ha offerto la chiave {key_type} {fp}). Qualcuno potrebbe intercettare la connessione, quindi è stata interrotta. Se la chiave del server è stata cambiata di proposito, rimuovi la vecchia voce da known_hosts e riconnettiti.",),
    "ja": ("警告: '{host}' の SSH ホスト鍵が ~/.ssh/known_hosts に保存された鍵と一致しません (サーバーが提示した鍵: {key_type} {fp})。通信が傍受されている可能性があるため、接続を中止しました。サーバーの鍵を意図的に変更した場合は、known_hosts から古いエントリを削除して再接続してください。",),
    "ko": ("경고: '{host}'의 SSH 호스트 키가 ~/.ssh/known_hosts에 저장된 키와 일치하지 않습니다(서버가 제시한 키: {key_type} {fp}). 누군가 연결을 가로채고 있을 수 있어 연결을 중단했습니다. 서버 키를 의도적으로 변경했다면 known_hosts에서 이전 항목을 삭제한 뒤 다시 연결하세요.",),
    "nb": ("ADVARSEL: SSH-vertsnøkkelen for '{host}' samsvarer ikke med nøkkelen lagret i ~/.ssh/known_hosts (serveren tilbød {key_type}-nøkkelen {fp}). Noen kan avlytte tilkoblingen, så den ble avbrutt. Hvis servernøkkelen ble endret med vilje, fjerner du den gamle oppføringen fra known_hosts og kobler til på nytt.",),
    "nl": ("WAARSCHUWING: de SSH-hostsleutel van '{host}' komt niet overeen met de sleutel in ~/.ssh/known_hosts (server bood {key_type}-sleutel {fp} aan). Mogelijk onderschept iemand de verbinding, daarom is deze afgebroken. Is de serversleutel bewust gewijzigd, verwijder dan de oude regel uit known_hosts en maak opnieuw verbinding.",),
    "nn": ("ÅTVARING: SSH-vertsnøkkelen for '{host}' samsvarar ikkje med nøkkelen lagra i ~/.ssh/known_hosts (tenaren tilbaud {key_type}-nøkkelen {fp}). Nokon kan avlytte tilkoplinga, så ho vart avbroten. Viss tenarnøkkelen vart endra med vilje, fjernar du den gamle oppføringa frå known_hosts og koplar til på nytt.",),
    "pl": ("OSTRZEŻENIE: klucz hosta SSH dla '{host}' nie zgadza się z kluczem zapisanym w ~/.ssh/known_hosts (serwer przedstawił klucz {key_type} {fp}). Ktoś może przechwytywać połączenie, dlatego zostało przerwane. Jeśli klucz serwera zmieniono celowo, usuń stary wpis z known_hosts i połącz się ponownie.",),
    "pt": ("AVISO: a chave de anfitrião SSH de '{host}' não corresponde à guardada em ~/.ssh/known_hosts (o servidor apresentou a chave {key_type} {fp}). Alguém pode estar a intercetar a ligação, por isso foi interrompida. Se a chave do servidor foi alterada de propósito, remova a entrada antiga de known_hosts e volte a ligar.",),
    "pt_BR": ("AVISO: a chave de host SSH de '{host}' não corresponde à salva em ~/.ssh/known_hosts (o servidor apresentou a chave {key_type} {fp}). Alguém pode estar interceptando a conexão, por isso ela foi interrompida. Se a chave do servidor foi alterada de propósito, remova a entrada antiga do known_hosts e conecte-se novamente.",),
    "ro": ("AVERTISMENT: cheia de gazdă SSH pentru '{host}' nu corespunde cu cea salvată în ~/.ssh/known_hosts (serverul a oferit cheia {key_type} {fp}). Este posibil ca cineva să intercepteze conexiunea, așa că a fost întreruptă. Dacă cheia serverului a fost schimbată intenționat, eliminați intrarea veche din known_hosts și reconectați-vă.",),
    "ru": ("ВНИМАНИЕ: SSH-ключ узла '{host}' не совпадает с ключом, сохранённым в ~/.ssh/known_hosts (сервер предъявил ключ {key_type} {fp}). Возможно, кто-то перехватывает соединение, поэтому оно прервано. Если ключ сервера был изменён намеренно, удалите старую запись из known_hosts и подключитесь снова.",),
    "sk": ("UPOZORNENIE: SSH kľúč hostiteľa '{host}' sa nezhoduje s kľúčom uloženým v ~/.ssh/known_hosts (server ponúkol kľúč {key_type} {fp}). Niekto možno odpočúva spojenie, preto bolo prerušené. Ak bol kľúč servera zmenený zámerne, odstráňte starý záznam z known_hosts a pripojte sa znova.",),
    "sl": ("OPOZORILO: SSH-ključ gostitelja '{host}' se ne ujema s ključem, shranjenim v ~/.ssh/known_hosts (strežnik je ponudil ključ {key_type} {fp}). Morda nekdo prestreza povezavo, zato je bila prekinjena. Če je bil ključ strežnika namerno spremenjen, odstranite stari vnos iz known_hosts in se znova povežite.",),
    "sr": ("УПОЗОРЕЊЕ: SSH кључ хоста '{host}' се не поклапа са кључем сачуваним у ~/.ssh/known_hosts (сервер је понудио кључ {key_type} {fp}). Неко можда пресреће везу, па је прекинута. Ако је кључ сервера намерно промењен, уклоните стари унос из known_hosts и поново се повежите.",),
    "sr@latin": ("UPOZORENJE: SSH ključ hosta '{host}' se ne poklapa sa ključem sačuvanim u ~/.ssh/known_hosts (server je ponudio ključ {key_type} {fp}). Neko možda presreće vezu, pa je prekinuta. Ako je ključ servera namerno promenjen, uklonite stari unos iz known_hosts i ponovo se povežite.",),
    "tr": ("UYARI: '{host}' için SSH ana bilgisayar anahtarı ~/.ssh/known_hosts dosyasında kayıtlı anahtarla eşleşmiyor (sunucu {key_type} anahtarı {fp} sundu). Bağlantı birisi tarafından dinleniyor olabilir, bu yüzden iptal edildi. Sunucu anahtarı bilerek değiştirildiyse eski kaydı known_hosts dosyasından silip yeniden bağlanın.",),
    "uk": ("УВАГА: SSH-ключ вузла '{host}' не збігається з ключем, збереженим у ~/.ssh/known_hosts (сервер надав ключ {key_type} {fp}). Можливо, хтось перехоплює з'єднання, тому його перервано. Якщо ключ сервера змінено навмисно, видаліть старий запис із known_hosts і підключіться знову.",),
    "zh_CN": ("警告：主机“{host}”的 SSH 主机密钥与 ~/.ssh/known_hosts 中保存的密钥不一致（服务器提供的是 {key_type} 密钥 {fp}）。连接可能正被他人劫持，已中止。如果服务器密钥确为有意更换，请从 known_hosts 中删除旧条目后重新连接。",),
    "zh_TW": ("警告：主機「{host}」的 SSH 主機金鑰與 ~/.ssh/known_hosts 中儲存的金鑰不符（伺服器提供的是 {key_type} 金鑰 {fp}）。連線可能遭到他人攔截，已中止。若伺服器金鑰確實是刻意更換，請從 known_hosts 中刪除舊項目後重新連線。",),
}

REF = "#: src/atbcmder/vfs/sftp_fsspec.py"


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
