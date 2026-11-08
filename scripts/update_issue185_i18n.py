#!/usr/bin/env python3
"""Add issue #185 trackpad swipe navigation strings to the .pot and all locales, then recompile .mo files."""
from __future__ import annotations

from pathlib import Path

from scripts.compile_mo import compile_po_to_mo
import scripts.update_issue125_i18n as base

REF = "#: src/atbcmder/ui/options/page_fileview.py"

IDS = [
    "Trackpad Navigation",
    "Swipe left/right with two fingers to go back/forward in folder history",
    "Equivalent to Option+Left / Option+Right. Vertical scrolling is not affected.",
]

TRANSLATIONS: dict[str, list[str]] = {
    "ar": ["التنقل بلوحة اللمس", "اسحب بإصبعين يسارًا/يمينًا للرجوع/التقدم في سجل المجلدات", "يعادل Option+يسار / Option+يمين. لا يتأثر التمرير العمودي."],
    "be": ["Навігацыя тачпадам", "Правядзіце двума пальцамі ўлева/управа, каб перайсці назад/наперад па гісторыі каталогаў", "Тое ж, што Option+Улева / Option+Управа. Вертыкальная пракрутка не закранаецца."],
    "bg": ["Навигация с тъчпад", "Плъзнете с два пръста наляво/надясно, за да се върнете назад/напред в историята на папките", "Същото като Option+Наляво / Option+Надясно. Вертикалното превъртане не се засяга."],
    "ca": ["Navegació amb el ratolí tàctil", "Llisqueu amb dos dits a l'esquerra/dreta per anar enrere/endavant a l'historial de carpetes", "Equival a Option+Esquerra / Option+Dreta. El desplaçament vertical no es veu afectat."],
    "cs": ["Navigace touchpadem", "Přejetím dvěma prsty doleva/doprava přejdete v historii složek zpět/vpřed", "Odpovídá Option+Vlevo / Option+Vpravo. Svislé posouvání není ovlivněno."],
    "da": ["Navigation med pegefelt", "Stryg til venstre/højre med to fingre for at gå tilbage/frem i mappehistorikken", "Svarer til Option+Venstre / Option+Højre. Lodret rulning påvirkes ikke."],
    "de": ["Trackpad-Navigation", "Mit zwei Fingern nach links/rechts wischen, um im Ordnerverlauf zurück/vorwärts zu gehen", "Entspricht Wahltaste+Links / Wahltaste+Rechts. Vertikales Scrollen bleibt unverändert."],
    "el": ["Πλοήγηση με επιφάνεια αφής", "Σαρώστε με δύο δάχτυλα αριστερά/δεξιά για μετάβαση πίσω/μπροστά στο ιστορικό φακέλων", "Ισοδυναμεί με Option+Αριστερά / Option+Δεξιά. Η κατακόρυφη κύλιση δεν επηρεάζεται."],
    "es": ["Navegación con el trackpad", "Desliza dos dedos a la izquierda/derecha para retroceder/avanzar en el historial de carpetas", "Equivale a Opción+Izquierda / Opción+Derecha. El desplazamiento vertical no se ve afectado."],
    "fr": ["Navigation au trackpad", "Balayer à deux doigts vers la gauche/droite pour reculer/avancer dans l'historique des dossiers", "Équivaut à Option+Gauche / Option+Droite. Le défilement vertical n'est pas affecté."],
    "hr": ["Navigacija dodirnom pločicom", "Povucite s dva prsta ulijevo/udesno za povratak/naprijed u povijesti mapa", "Isto kao Option+Lijevo / Option+Desno. Okomito pomicanje nije zahvaćeno."],
    "hu": ["Navigálás érintőpaddal", "Két ujjal balra/jobbra húzva vissza-/előrelép a mappaelőzményekben", "Megfelel az Option+Bal / Option+Jobb billentyűknek. A függőleges görgetést nem érinti."],
    "it": ["Navigazione con trackpad", "Scorri con due dita a sinistra/destra per tornare indietro/andare avanti nella cronologia delle cartelle", "Equivale a Opzione+Sinistra / Opzione+Destra. Lo scorrimento verticale non viene influenzato."],
    "ja": ["トラックパッドでのナビゲーション", "2本指で左右にスワイプしてフォルダー履歴を戻る/進む", "Option+← / Option+→ と同じ動作です。縦スクロールには影響しません。"],
    "ko": ["트랙패드 탐색", "두 손가락으로 왼쪽/오른쪽으로 쓸어 폴더 기록에서 뒤로/앞으로 이동", "Option+왼쪽 / Option+오른쪽과 같습니다. 세로 스크롤에는 영향을 주지 않습니다."],
    "nb": ["Navigering med styreflate", "Sveip til venstre/høyre med to fingre for å gå tilbake/fram i mappehistorikken", "Tilsvarer Option+Venstre / Option+Høyre. Loddrett rulling påvirkes ikke."],
    "nl": ["Navigatie met trackpad", "Veeg met twee vingers naar links/rechts om terug/vooruit te gaan in de mapgeschiedenis", "Gelijk aan Option+Links / Option+Rechts. Verticaal scrollen wordt niet beïnvloed."],
    "nn": ["Navigering med styreflate", "Sveip til venstre/høgre med to fingrar for å gå tilbake/fram i mappehistorikken", "Svarar til Option+Venstre / Option+Høgre. Loddrett rulling vert ikkje påverka."],
    "pl": ["Nawigacja gładzikiem", "Przesuń dwoma palcami w lewo/prawo, aby przejść wstecz/dalej w historii folderów", "Odpowiada Option+Lewo / Option+Prawo. Przewijanie w pionie działa bez zmian."],
    "pt": ["Navegação com o trackpad", "Deslize dois dedos para a esquerda/direita para recuar/avançar no histórico de pastas", "Equivale a Option+Esquerda / Option+Direita. O deslocamento vertical não é afetado."],
    "pt_BR": ["Navegação pelo trackpad", "Deslize dois dedos para a esquerda/direita para voltar/avançar no histórico de pastas", "Equivale a Option+Esquerda / Option+Direita. A rolagem vertical não é afetada."],
    "ro": ["Navigare cu trackpadul", "Glisați cu două degete la stânga/dreapta pentru a merge înapoi/înainte în istoricul dosarelor", "Echivalent cu Option+Stânga / Option+Dreapta. Derularea verticală nu este afectată."],
    "ru": ["Навигация трекпадом", "Проведите двумя пальцами влево/вправо, чтобы перейти назад/вперёд по истории папок", "То же, что Option+Влево / Option+Вправо. Вертикальная прокрутка не затрагивается."],
    "sk": ["Navigácia touchpadom", "Potiahnutím dvoma prstami doľava/doprava prejdete v histórii priečinkov späť/dopredu", "Zodpovedá Option+Vľavo / Option+Vpravo. Zvislé posúvanie nie je ovplyvnené."],
    "sl": ["Krmarjenje s sledilno ploščico", "Z dvema prstoma podrsajte levo/desno za premik nazaj/naprej po zgodovini map", "Enako kot Option+Levo / Option+Desno. Navpično drsenje ostane nespremenjeno."],
    "sr": ["Навигација додирном таблом", "Превуците са два прста улево/удесно за назад/напред кроз историју фасцикли", "Исто као Option+Лево / Option+Десно. Усправно померање није захваћено."],
    "sr@latin": ["Navigacija dodirnom tablom", "Prevucite sa dva prsta ulevo/udesno za nazad/napred kroz istoriju fascikli", "Isto kao Option+Levo / Option+Desno. Uspravno pomeranje nije zahvaćeno."],
    "tr": ["İzleme dörtgeni ile gezinme", "Klasör geçmişinde geri/ileri gitmek için iki parmakla sola/sağa kaydırın", "Option+Sol / Option+Sağ ile aynıdır. Dikey kaydırma etkilenmez."],
    "uk": ["Навігація трекпадом", "Проведіть двома пальцями ліворуч/праворуч, щоб перейти назад/вперед історією тек", "Те саме, що Option+Ліворуч / Option+Праворуч. Вертикальне прокручування не змінюється."],
    "zh_CN": ["触控板导航", "双指向左/右轻扫，在文件夹历史中后退/前进", "等同于 Option+← / Option+→，不影响上下滚动。"],
    "zh_TW": ["觸控式軌跡板導覽", "雙指向左/右滑動，在檔案夾歷程中返回/前進", "等同於 Option+← / Option+→，不影響上下捲動。"],
}


def main() -> None:
    base.REF = REF  # reuse the upsert helper with this issue's source reference
    locale_dir = Path("src/atbcmder/locale")
    for lang, strs in TRANSLATIONS.items():
        assert len(strs) == len(IDS), lang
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
