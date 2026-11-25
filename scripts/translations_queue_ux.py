"""Curated 'Add To Queue' feedback terminology (issue #260) for every supported catalog.

Run ``python -m scripts.translations_queue_ux`` to write these msgstrs into each
``.po`` file and recompile the ``.mo`` catalogs.
"""
from __future__ import annotations

from pathlib import Path

MESSAGES = (
    "Queue #%d (%d active)",
    "Add to background queue #1 (F2)",
    "Queue: %d",
    "%d queued operation(s) in progress. Click for details.",
    "Added to Queue #%d",
    "Queued operation",
    "Queued operation failed: %s",
    "Queued Operation Failed",
    "A background queue operation failed: %s",
)

_ROWS = {
    "zh_CN": "队列 #%d（%d 个进行中）|添加到后台队列 #1（F2）|队列：%d|%d 个排队操作正在进行，点击查看详情。|已添加到队列 #%d|排队操作|排队操作失败：%s|排队操作失败|后台队列中的操作失败：%s",
    "zh_TW": "佇列 #%d（%d 個進行中）|加入背景佇列 #1（F2）|佇列：%d|%d 個排隊作業正在進行，按一下查看詳細資料。|已加入佇列 #%d|排隊作業|排隊作業失敗：%s|排隊作業失敗|背景佇列中的作業失敗：%s",
    "ja": "キュー #%d（%d 件実行中）|バックグラウンドキュー #1 に追加（F2）|キュー：%d|%d 件のキュー操作を実行中です。クリックで詳細を表示します。|キュー #%d に追加しました|キュー操作|キュー操作に失敗しました：%s|キュー操作の失敗|バックグラウンドキューの操作に失敗しました：%s",
    "ko": "대기열 #%d (%d개 진행 중)|백그라운드 대기열 #1에 추가 (F2)|대기열: %d|대기열 작업 %d개가 진행 중입니다. 클릭하면 자세히 볼 수 있습니다.|대기열 #%d에 추가함|대기열 작업|대기열 작업 실패: %s|대기열 작업 실패|백그라운드 대기열 작업이 실패했습니다: %s",
    "de": "Warteschlange #%d (%d aktiv)|Zur Hintergrund-Warteschlange #1 hinzufügen (F2)|Warteschlange: %d|%d Vorgang/Vorgänge in der Warteschlange aktiv. Klicken für Details.|Zur Warteschlange #%d hinzugefügt|Vorgang in der Warteschlange|Vorgang in der Warteschlange fehlgeschlagen: %s|Warteschlangen-Vorgang fehlgeschlagen|Ein Vorgang in der Hintergrund-Warteschlange ist fehlgeschlagen: %s",
    "fr": "File d'attente n°%d (%d en cours)|Ajouter à la file d'attente n°1 en arrière-plan (F2)|File d'attente : %d|%d opération(s) en file d'attente en cours. Cliquez pour les détails.|Ajouté à la file d'attente n°%d|Opération en file d'attente|Échec de l'opération en file d'attente : %s|Échec d'une opération en file d'attente|Une opération de la file d'attente en arrière-plan a échoué : %s",
    "es": "Cola n.º %d (%d activas)|Añadir a la cola en segundo plano n.º 1 (F2)|Cola: %d|%d operación(es) en cola en curso. Haga clic para ver detalles.|Añadido a la cola n.º %d|Operación en cola|Error en la operación en cola: %s|Error en la operación en cola|Ha fallado una operación de la cola en segundo plano: %s",
    "it": "Coda n. %d (%d attive)|Aggiungi alla coda in background n. 1 (F2)|Coda: %d|%d operazione/i in coda in corso. Fai clic per i dettagli.|Aggiunto alla coda n. %d|Operazione in coda|Operazione in coda non riuscita: %s|Operazione in coda non riuscita|Un'operazione della coda in background non è riuscita: %s",
    "pt": "Fila n.º %d (%d ativas)|Adicionar à fila em segundo plano n.º 1 (F2)|Fila: %d|%d operação(ões) em fila em curso. Clique para ver detalhes.|Adicionado à fila n.º %d|Operação em fila|Falha na operação em fila: %s|Falha na operação em fila|Falhou uma operação da fila em segundo plano: %s",
    "pt_BR": "Fila nº %d (%d ativas)|Adicionar à fila em segundo plano nº 1 (F2)|Fila: %d|%d operação(ões) na fila em andamento. Clique para ver detalhes.|Adicionado à fila nº %d|Operação na fila|Falha na operação da fila: %s|Falha na operação da fila|Uma operação da fila em segundo plano falhou: %s",
    "ru": "Очередь №%d (активных: %d)|Добавить в фоновую очередь №1 (F2)|Очередь: %d|Выполняется операций в очереди: %d. Щёлкните для подробностей.|Добавлено в очередь №%d|Операция в очереди|Сбой операции в очереди: %s|Сбой операции в очереди|Операция в фоновой очереди завершилась ошибкой: %s",
    "uk": "Черга №%d (активних: %d)|Додати до фонової черги №1 (F2)|Черга: %d|Виконується операцій у черзі: %d. Клацніть, щоб переглянути подробиці.|Додано до черги №%d|Операція в черзі|Збій операції в черзі: %s|Збій операції в черзі|Операція у фоновій черзі завершилася помилкою: %s",
    "be": "Чарга №%d (актыўных: %d)|Дадаць у фонавую чаргу №1 (F2)|Чарга: %d|Выконваецца аперацый у чарзе: %d. Націсніце, каб убачыць падрабязнасці.|Дададзена ў чаргу №%d|Аперацыя ў чарзе|Збой аперацыі ў чарзе: %s|Збой аперацыі ў чарзе|Аперацыя ў фонавай чарзе завяршылася памылкай: %s",
    "bg": "Опашка №%d (активни: %d)|Добавяне към фонова опашка №1 (F2)|Опашка: %d|Изпълняват се операции в опашката: %d. Щракнете за подробности.|Добавено към опашка №%d|Операция в опашката|Неуспешна операция в опашката: %s|Неуспешна операция в опашката|Операция във фоновата опашка е неуспешна: %s",
    "ca": "Cua núm. %d (%d actives)|Afegeix a la cua en segon pla núm. 1 (F2)|Cua: %d|%d operació(ns) en cua en curs. Feu clic per veure'n els detalls.|S'ha afegit a la cua núm. %d|Operació en cua|Ha fallat l'operació en cua: %s|Ha fallat una operació en cua|Ha fallat una operació de la cua en segon pla: %s",
    "cs": "Fronta č. %d (aktivních: %d)|Přidat do fronty na pozadí č. 1 (F2)|Fronta: %d|Probíhající operace ve frontě: %d. Klepnutím zobrazíte podrobnosti.|Přidáno do fronty č. %d|Operace ve frontě|Operace ve frontě selhala: %s|Operace ve frontě selhala|Operace ve frontě na pozadí selhala: %s",
    "sk": "Front č. %d (aktívnych: %d)|Pridať do frontu na pozadí č. 1 (F2)|Front: %d|Prebiehajúce operácie vo fronte: %d. Kliknutím zobrazíte podrobnosti.|Pridané do frontu č. %d|Operácia vo fronte|Operácia vo fronte zlyhala: %s|Operácia vo fronte zlyhala|Operácia vo fronte na pozadí zlyhala: %s",
    "pl": "Kolejka nr %d (aktywne: %d)|Dodaj do kolejki w tle nr 1 (F2)|Kolejka: %d|Trwające operacje w kolejce: %d. Kliknij, aby zobaczyć szczegóły.|Dodano do kolejki nr %d|Operacja w kolejce|Operacja w kolejce nie powiodła się: %s|Niepowodzenie operacji w kolejce|Operacja w kolejce w tle nie powiodła się: %s",
    "nl": "Wachtrij #%d (%d actief)|Toevoegen aan achtergrondwachtrij #1 (F2)|Wachtrij: %d|%d bewerking(en) in de wachtrij bezig. Klik voor details.|Toegevoegd aan wachtrij #%d|Bewerking in wachtrij|Bewerking in wachtrij mislukt: %s|Bewerking in wachtrij mislukt|Een bewerking in de achtergrondwachtrij is mislukt: %s",
    "da": "Kø nr. %d (%d aktive)|Føj til baggrundskø nr. 1 (F2)|Kø: %d|%d handling(er) i køen er i gang. Klik for detaljer.|Føjet til kø nr. %d|Handling i kø|Handling i kø mislykkedes: %s|Handling i kø mislykkedes|En handling i baggrundskøen mislykkedes: %s",
    "nb": "Kø nr. %d (%d aktive)|Legg til i bakgrunnskø nr. 1 (F2)|Kø: %d|%d operasjon(er) i køen pågår. Klikk for detaljer.|Lagt til i kø nr. %d|Operasjon i kø|Operasjon i kø mislyktes: %s|Operasjon i kø mislyktes|En operasjon i bakgrunnskøen mislyktes: %s",
    "nn": "Kø nr. %d (%d aktive)|Legg til i bakgrunnskø nr. 1 (F2)|Kø: %d|%d operasjon(ar) i køen pågår. Klikk for detaljar.|Lagt til i kø nr. %d|Operasjon i kø|Operasjon i kø mislukkast: %s|Operasjon i kø mislukkast|Ein operasjon i bakgrunnskøen mislukkast: %s",
    "el": "Ουρά #%d (%d ενεργές)|Προσθήκη στην ουρά παρασκηνίου #1 (F2)|Ουρά: %d|Εκτελούνται %d λειτουργίες στην ουρά. Κάντε κλικ για λεπτομέρειες.|Προστέθηκε στην ουρά #%d|Λειτουργία σε ουρά|Αποτυχία λειτουργίας σε ουρά: %s|Αποτυχία λειτουργίας σε ουρά|Μια λειτουργία της ουράς παρασκηνίου απέτυχε: %s",
    "hr": "Red br. %d (aktivnih: %d)|Dodaj u pozadinski red br. 1 (F2)|Red: %d|Operacija u redu u tijeku: %d. Kliknite za pojedinosti.|Dodano u red br. %d|Operacija u redu|Operacija u redu nije uspjela: %s|Operacija u redu nije uspjela|Operacija u pozadinskom redu nije uspjela: %s",
    "sl": "Čakalna vrsta št. %d (aktivnih: %d)|Dodaj v čakalno vrsto v ozadju št. 1 (F2)|Čakalna vrsta: %d|Operacije v čakalni vrsti v teku: %d. Kliknite za podrobnosti.|Dodano v čakalno vrsto št. %d|Operacija v čakalni vrsti|Operacija v čakalni vrsti ni uspela: %s|Operacija v čakalni vrsti ni uspela|Operacija v čakalni vrsti v ozadju ni uspela: %s",
    "sr": "Ред бр. %d (активних: %d)|Додај у позадински ред бр. 1 (F2)|Ред: %d|Операција у реду у току: %d. Кликните за детаље.|Додато у ред бр. %d|Операција у реду|Операција у реду није успела: %s|Операција у реду није успела|Операција у позадинском реду није успела: %s",
    "sr@latin": "Red br. %d (aktivnih: %d)|Dodaj u pozadinski red br. 1 (F2)|Red: %d|Operacija u redu u toku: %d. Kliknite za detalje.|Dodato u red br. %d|Operacija u redu|Operacija u redu nije uspela: %s|Operacija u redu nije uspela|Operacija u pozadinskom redu nije uspela: %s",
    "hu": "%d. sor (%d aktív)|Hozzáadás az 1. háttérsorhoz (F2)|Sor: %d|%d sorba állított művelet van folyamatban. Kattintson a részletekért.|Hozzáadva a(z) %d. sorhoz|Sorba állított művelet|A sorba állított művelet sikertelen: %s|Sikertelen sorba állított művelet|Egy háttérsorban lévő művelet sikertelen: %s",
    "ro": "Coada nr. %d (%d active)|Adaugă în coada de fundal nr. 1 (F2)|Coadă: %d|%d operațiune/operațiuni din coadă în desfășurare. Faceți clic pentru detalii.|Adăugat în coada nr. %d|Operațiune din coadă|Operațiunea din coadă a eșuat: %s|Operațiune din coadă eșuată|O operațiune din coada de fundal a eșuat: %s",
    "tr": "Kuyruk #%d (%d etkin)|Arka plan kuyruğu #1'e ekle (F2)|Kuyruk: %d|Kuyruktaki %d işlem sürüyor. Ayrıntılar için tıklayın.|Kuyruk #%d'e eklendi|Kuyruktaki işlem|Kuyruktaki işlem başarısız oldu: %s|Kuyruktaki işlem başarısız|Arka plan kuyruğundaki bir işlem başarısız oldu: %s",
    "ar": "قائمة الانتظار #%d (%d نشطة)|إضافة إلى قائمة الانتظار الخلفية #1 (F2)|قائمة الانتظار: %d|%d عملية في قائمة الانتظار قيد التنفيذ. انقر لعرض التفاصيل.|أُضيفت إلى قائمة الانتظار #%d|عملية في قائمة الانتظار|فشلت العملية في قائمة الانتظار: %s|فشل عملية في قائمة الانتظار|فشلت عملية في قائمة الانتظار الخلفية: %s",
}

TRANSLATIONS: dict[str, dict[str, str]] = {
    language: dict(zip(MESSAGES, row.split("|"), strict=True))
    for language, row in _ROWS.items()
}


def apply(locale_dir: Path = Path("src/atbcmder/locale")) -> None:
    """Fill the empty msgstrs of these messages in each catalog and recompile its .mo.

    Edits only the matching ``msgstr ""`` lines so the rest of each file is untouched.
    """
    from scripts.compile_mo import compile_po_to_mo

    for language, messages in TRANSLATIONS.items():
        po_path = locale_dir / language / "LC_MESSAGES" / "atbcmder.po"
        text = po_path.read_text(encoding="utf-8")
        for msgid, msgstr in messages.items():
            escaped = msgstr.replace("\\", "\\\\").replace('"', '\\"')
            text = text.replace(f'msgid "{msgid}"\nmsgstr ""\n', f'msgid "{msgid}"\nmsgstr "{escaped}"\n')
        po_path.write_text(text, encoding="utf-8")
        compile_po_to_mo(po_path, po_path.with_suffix(".mo"))


if __name__ == "__main__":
    apply()
