#!/usr/bin/env python3
"""
Patch and polish Module 1 (Main Window, Menus, Toolbars, Status Bar)
translations across Tier-1 languages: zh_CN, zh_TW, ja, ko, de, fr, ru, es.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo
from scripts.sync_all_translations import extract_placeholders, validate_and_fix_placeholders
from scripts.glossary_data import CURATED_TRANSLATIONS

M1_POLISHED = {
    "Building Flat View...": {
        "zh_CN": "正在构建平铺视图...",
        "zh_TW": "正在建置平鋪檢視...",
        "ja": "フラット表示を構築中...",
        "ko": "플랫 보기 생성 중...",
        "de": "Flache Ansicht wird erstellt...",
        "fr": "Génération de la vue à plat...",
        "ru": "Построение плоского списка...",
        "es": "Generando vista plana..."
    },
    "Go to Parent Directory": {
        "zh_CN": "转到上级目录",
        "zh_TW": "移至上層目錄",
        "ja": "親フォルダーへ移動",
        "ko": "상위 디렉터리로 이동",
        "de": "Zum übergeordneten Ordner wechseln",
        "fr": "Remonter au dossier parent",
        "ru": "Перейти в родительский каталог",
        "es": "Subir a la carpeta superior"
    },
    "Tab (switch panel), Ctrl+R (refresh), Ctrl+D (hotlist)": {
        "zh_CN": "Tab (切换面板), Ctrl+R (刷新), Ctrl+D (路径收藏夹)",
        "zh_TW": "Tab (切換面板), Ctrl+R (重新整理), Ctrl+D (常用目錄)",
        "ja": "Tab (パネル切り替え), Ctrl+R (更新), Ctrl+D (ブックマーク)",
        "ko": "Tab (패널 전환), Ctrl+R (새로 고침), Ctrl+D (즐겨찾기)",
        "de": "Tab (Panel wechseln), Strg+R (Aktualisieren), Strg+D (Verzeichnisliste)",
        "fr": "Tab (changer de panneau), Ctrl+R (actualiser), Ctrl+D (dossiers favoris)",
        "ru": "Tab (сменить панель), Ctrl+R (обновить), Ctrl+D (избранные каталоги)",
        "es": "Tab (cambiar panel), Ctrl+R (actualizar), Ctrl+D (carpetas favoritas)"
    },
    "Ctrl+N (new tab), Ctrl+W (close tab), Ctrl+Tab (next tab)": {
        "zh_CN": "Ctrl+N (新建标签页), Ctrl+W (关闭标签页), Ctrl+Tab (下一标签页)",
        "zh_TW": "Ctrl+N (新增分頁), Ctrl+W (關閉分頁), Ctrl+Tab (下一分頁)",
        "ja": "Ctrl+N (新規タブ), Ctrl+W (タブを閉じる), Ctrl+Tab (次のタブ)",
        "ko": "Ctrl+N (새 탭), Ctrl+W (탭 닫기), Ctrl+Tab (다음 탭)",
        "de": "Strg+N (Neuer Tab), Strg+W (Tab schließen), Strg+Tab (Nächster Tab)",
        "fr": "Ctrl+N (nouvel onglet), Ctrl+W (fermer l'onglet), Ctrl+Tab (onglet suivant)",
        "ru": "Ctrl+N (новая вкладка), Ctrl+W (закрыть вкладку), Ctrl+Tab (следующая вкладка)",
        "es": "Ctrl+N (nueva pestaña), Ctrl+W (cerrar pestaña), Ctrl+Tab (siguiente pestaña)"
    },
    "Confirm Delete": {
        "zh_CN": "确认删除",
        "zh_TW": "確認刪除",
        "ja": "削除の確認",
        "ko": "삭제 확인",
        "de": "Löschen bestätigen",
        "fr": "Confirmer la suppression",
        "ru": "Подтвердить удаление",
        "es": "Confirmar eliminación"
    },
    "Confirm Exit": {
        "zh_CN": "确认退出",
        "zh_TW": "確認結束",
        "ja": "終了の確認",
        "ko": "종료 확인",
        "de": "Beenden bestätigen",
        "fr": "Confirmer la fermeture",
        "ru": "Подтвердить выход",
        "es": "Confirmar salida"
    },
    "Confirm Network Delete": {
        "zh_CN": "确认删除网络文件",
        "zh_TW": "確認刪除網路檔案",
        "ja": "ネットワーク上のファイル削除の確認",
        "ko": "네트워크 파일 삭제 확인",
        "de": "Löschen im Netzwerk bestätigen",
        "fr": "Confirmer la suppression sur le réseau",
        "ru": "Подтвердить удаление по сети",
        "es": "Confirmar eliminación en red"
    },
    "Confirm Wipe": {
        "zh_CN": "确认彻底粉碎/擦除",
        "zh_TW": "確認徹底抹除",
        "ja": "完全消去の確認",
        "ko": "완전 삭제 확인",
        "de": "Sicheres Löschen bestätigen",
        "fr": "Confirmer l'effacement sécurisé",
        "ru": "Подтвердить безвозвратное удаление",
        "es": "Confirmar borrado seguro"
    },
    "Choose...": {
        "zh_CN": "选择...",
        "zh_TW": "選擇...",
        "ja": "選択...",
        "ko": "선택...",
        "de": "Auswählen...",
        "fr": "Choisir...",
        "ru": "Выбрать...",
        "es": "Seleccionar..."
    },
    "Check for &Updates": {
        "zh_CN": "检查更新(&U)",
        "zh_TW": "檢查更新(&U)",
        "ja": "アップデートを確認(&U)",
        "ko": "업데이트 확인(&U)",
        "de": "Nach &Updates suchen...",
        "fr": "Rechercher des &mises à jour...",
        "ru": "Проверить &обновления...",
        "es": "Buscar &actualizaciones..."
    },
    "Click for System Details": {
        "zh_CN": "点击查看系统详情",
        "zh_TW": "按一下以檢視系統詳細資訊",
        "ja": "クリックしてシステム詳細を表示",
        "ko": "클릭하여 시스템 세부정보 확인",
        "de": "Klicken für Systemdetails",
        "fr": "Cliquer pour les détails système",
        "ru": "Нажмите для просмотра сведений о системе",
        "es": "Hacer clic para ver detalles del sistema"
    },
    "&Manage Connections...": {
        "zh_CN": "管理连接(&M)...",
        "zh_TW": "管理連線(&M)...",
        "ja": "接続の管理(&M)...",
        "ko": "연결 관리(&M)...",
        "de": "&Verbindungen verwalten...",
        "fr": "&Gérer les connexions...",
        "ru": "&Управление подключениями...",
        "es": "&Gestionar conexiones..."
    },
    "&Quick Connect...": {
        "zh_CN": "快速连接(&Q)...",
        "zh_TW": "快速連線(&Q)...",
        "ja": "クイック接続(&Q)...",
        "ko": "빠른 연결(&Q)...",
        "de": "&Schnellverbindung...",
        "fr": "Connexion &rapide...",
        "ru": "&Быстрое подключение...",
        "es": "Conexión &rápida..."
    },
    "&Saved Connections": {
        "zh_CN": "已保存的连接(&S)",
        "zh_TW": "已儲存的連線(&S)",
        "ja": "保存済みの接続(&S)",
        "ko": "저장된 연결(&S)",
        "de": "&Gespeicherte Verbindungen",
        "fr": "Connexions &enregistrées",
        "ru": "&Сохранённые подключения",
        "es": "Conexiones &guardadas"
    },
    "(No saved connections)": {
        "zh_CN": "(无已保存的连接)",
        "zh_TW": "(無已儲存的連線)",
        "ja": "(保存済みの接続はありません)",
        "ko": "(저장된 연결 없음)",
        "de": "(Keine gespeicherten Verbindungen)",
        "fr": "(Aucune connexion enregistrée)",
        "ru": "(Нет сохранённых подключений)",
        "es": "(No hay conexiones guardadas)"
    },
    "&Refresh": {
        "zh_CN": "刷新(&R)",
        "zh_TW": "重新整理(&R)",
        "ja": "更新(&R)",
        "ko": "새로 고침(&R)",
        "de": "&Aktualisieren",
        "fr": "&Actualiser",
        "ru": "&Обновить",
        "es": "&Actualizar"
    },
    "Refresh": {
        "zh_CN": "刷新",
        "zh_TW": "重新整理",
        "ja": "更新",
        "ko": "새로 고침",
        "de": "Aktualisieren",
        "fr": "Actualiser",
        "ru": "Обновить",
        "es": "Actualizar"
    },
    "Refresh Interval": {
        "zh_CN": "刷新时间间隔",
        "zh_TW": "重新整理間隔",
        "ja": "更新間隔",
        "ko": "새로 고침 간격",
        "de": "Aktualisierungsintervall",
        "fr": "Intervalle d'actualisation",
        "ru": "Интервал обновления",
        "es": "Intervalo de actualización"
    },
    "Tail mode active (auto-refresh)": {
        "zh_CN": "实时跟踪模式开启 (自动刷新)",
        "zh_TW": "即時追蹤模式已啟用 (自動重新整理)",
        "ja": "追従モード有効 (自動更新)",
        "ko": "실시간 추적 모드 활성 (자동 새로 고침)",
        "de": "Folgemodus aktiv (autom. Aktualisierung)",
        "fr": "Mode suivi actif (actualisation automatique)",
        "ru": "Режим слежения активен (автообновление)",
        "es": "Modo seguimiento activo (actualización automática)"
    },
    "&Tabs": {
        "zh_CN": "标签页(&T)",
        "zh_TW": "分頁(&T)",
        "ja": "タブ(&T)",
        "ko": "탭(&T)",
        "de": "&Tabs",
        "fr": "&Onglets",
        "ru": "Вк&ладки",
        "es": "Pes&tañas"
    },
    "&Tools": {
        "zh_CN": "工具(&T)",
        "zh_TW": "工具(&T)",
        "ja": "ツール(&T)",
        "ko": "도구(&T)",
        "de": "&Tools",
        "fr": "&Outils",
        "ru": "&Инструменты",
        "es": "&Herramientas"
    },
    "&Thumbnails view": {
        "zh_CN": "缩略图视图(&T)",
        "zh_TW": "縮圖檢視(&T)",
        "ja": "サムネイル表示(&T)",
        "ko": "썸네일 보기(&T)",
        "de": "&Miniaturansicht",
        "fr": "Mode &miniatures",
        "ru": "Режим &эскизов",
        "es": "Vista de &miniaturas"
    },
    "&Flat view": {
        "zh_CN": "平铺视图(&F)",
        "zh_TW": "平鋪檢視(&F)",
        "ja": "フラット表示(&F)",
        "ko": "플랫 보기(&F)",
        "de": "&Flache Ansicht",
        "fr": "Vue &plate",
        "ru": "Показать все фа&йлы без подкаталогов",
        "es": "Vista &plana"
    },
    "&Horizontal Panels Mode": {
        "zh_CN": "水平双面板模式(&H)",
        "zh_TW": "水平雙面板模式(&H)",
        "ja": "水平パネル表示(&H)",
        "ko": "가로 분할 패널(&H)",
        "de": "&Horizontale Panele",
        "fr": "Mode &horizontal des panneaux",
        "ru": "&Панели одна над другой",
        "es": "Paneles en modo &horizontal"
    },
    "&Keyboard": {
        "zh_CN": "快捷键索引(&K)",
        "zh_TW": "快速鍵清單(&K)",
        "ja": "ショートカットキー一覧(&K)",
        "ko": "단축키 목록(&K)",
        "de": "&Tastaturkürzel",
        "fr": "Raccourcis &clavier",
        "ru": "&Горячие клавиши",
        "es": "Atajos de &teclado"
    },
    "&New Tab": {
        "zh_CN": "新建标签页(&N)",
        "zh_TW": "新增分頁(&N)",
        "ja": "新規タブ(&N)",
        "ko": "새 탭(&N)",
        "de": "&Neuer Tab",
        "fr": "&Nouvel onglet",
        "ru": "Н&овая вкладка",
        "es": "&Pestaña nueva"
    },
    "&Close Tab": {
        "zh_CN": "关闭标签页(&C)",
        "zh_TW": "關閉分頁(&C)",
        "ja": "タブを閉じる(&C)",
        "ko": "탭 닫기(&C)",
        "de": "Tab &schließen",
        "fr": "&Fermer l'onglet",
        "ru": "&Закрыть вкладку",
        "es": "&Cerrar pestaña"
    },
    "&Rename Tab": {
        "zh_CN": "重命名标签页(&R)",
        "zh_TW": "重新命名分頁(&R)",
        "ja": "タブの名前を変更(&R)",
        "ko": "탭 이름 바꾸기(&R)",
        "de": "Tab &umbenennen",
        "fr": "Re&nommer l'onglet",
        "ru": "Переи&меновать вкладку",
        "es": "&Renombrar pestaña"
    },
    "&Copy All Tabs to Opposite Panel": {
        "zh_CN": "复制所有标签页到对侧面板(&C)",
        "zh_TW": "複製所有分頁至對側面板(&C)",
        "ja": "反対側のパネルへ全タブをコピー(&C)",
        "ko": "모든 탭을 반대쪽 패널로 복사(&C)",
        "de": "Alle Tabs ins gegenüberliegende Panel &kopieren",
        "fr": "&Copier tous les onglets vers l'autre panneau",
        "ru": "&Копировать все вкладки на соседнюю панель",
        "es": "&Copiar todas las pestañas al panel opuesto"
    },
    "&Save Tabs to File": {
        "zh_CN": "保存标签页列表至文件(&S)",
        "zh_TW": "儲存分頁清單至檔案(&S)",
        "ja": "タブ構成をファイルに保存(&S)",
        "ko": "파일에 탭 목록 저장(&S)",
        "de": "Tabs in Datei &speichern",
        "fr": "&Enregistrer les onglets dans un fichier",
        "ru": "&Сохранить вкладки в файл",
        "es": "&Guardar pestañas en archivo"
    },
    "&Load Tabs from File": {
        "zh_CN": "从文件加载标签页列表(&L)",
        "zh_TW": "從檔案載入分頁清單(&L)",
        "ja": "ファイルからタブ構成を読み込む(&L)",
        "ko": "파일에서 탭 목록 불러오기(&L)",
        "de": "Tabs aus Datei &laden",
        "fr": "&Charger les onglets depuis un fichier",
        "ru": "&Загрузить вкладки из файла",
        "es": "&Cargar pestañas desde archivo"
    },
    "&Quick View Panel": {
        "zh_CN": "快速预览面板(&Q)",
        "zh_TW": "快速預覽面板(&Q)",
        "ja": "クイックビューパネル(&Q)",
        "ko": "빠른 미리보기 패널(&Q)",
        "de": "&Schnellansicht-Panel",
        "fr": "Panneau de prévisualisation &rapide",
        "ru": "Панель &быстрого просмотра",
        "es": "Panel de vista &rápida"
    },
    "&Verify Checksum...": {
        "zh_CN": "验证校验码(&V)...",
        "zh_TW": "驗證總和檢查碼(&V)...",
        "ja": "チェックサムを検証(&V)…",
        "ko": "체크섬 검증(&V)...",
        "de": "Prüfsumme &verifizieren …",
        "fr": "&Vérifier la somme de contrôle...",
        "ru": "Про&верить контрольные суммы...",
        "es": "&Verificar suma de control..."
    },
    "Calculate Check&sum...": {
        "zh_CN": "计算校验码(&S)...",
        "zh_TW": "計算總和檢查碼(&S)...",
        "ja": "チェックサムを計算(&S)…",
        "ko": "체크섬 계산(&S)...",
        "de": "Prüf&summe berechnen …",
        "fr": "Calculer la &somme de contrôle...",
        "ru": "Посчитать &контрольные суммы...",
        "es": "Calcular &suma de control..."
    },
    "Close All Tabs": {
        "zh_CN": "关闭所有标签页",
        "zh_TW": "關閉所有分頁",
        "ja": "すべてのタブを閉じる",
        "ko": "모든 탭 닫기",
        "de": "Alle Tabs schließen",
        "fr": "Fermer tous les onglets",
        "ru": "Закрыть все вкладки",
        "es": "Cerrar todas las pestañas"
    },
    "Close &All Tabs": {
        "zh_CN": "关闭所有标签页(&A)",
        "zh_TW": "關閉所有分頁(&A)",
        "ja": "すべてのタブを閉じる(&A)",
        "ko": "모든 탭 닫기(&A)",
        "de": "&Alle Tabs schließen",
        "fr": "Fermer &tous les onglets",
        "ru": "Закрыть &все вкладки",
        "es": "Cerrar tod&as las pestañas"
    },
    "Close Duplicate Tabs": {
        "zh_CN": "关闭重复标签页",
        "zh_TW": "關閉重複分頁",
        "ja": "重複しているタブを閉じる",
        "ko": "중복 탭 닫기",
        "de": "Doppelte Tabs schließen",
        "fr": "Fermer les onglets doublons",
        "ru": "Закрыть дубликаты вкладок",
        "es": "Cerrar pestañas duplicadas"
    },
    "Enter folder name:": {
        "zh_CN": "输入文件夹名称:",
        "zh_TW": "輸入資料夾名稱:",
        "ja": "フォルダー名を入力:",
        "ko": "폴더 이름 입력:",
        "de": "Ordnername eingeben:",
        "fr": "Nom du dossier\xa0:",
        "ru": "Введите имя папки:",
        "es": "Introducir nombre de carpeta:"
    },
    "Enter name of new file:": {
        "zh_CN": "输入新文件名称:",
        "zh_TW": "輸入新檔案名稱:",
        "ja": "新規ファイル名を入力:",
        "ko": "새 파일 이름 입력:",
        "de": "Neuen Dateinamen eingeben:",
        "fr": "Nom du nouveau fichier\xa0:",
        "ru": "Введите имя нового файла:",
        "es": "Introducir nombre del nuevo archivo:"
    },
    "Enter new tab name:": {
        "zh_CN": "输入新标签页名称:",
        "zh_TW": "輸入新分頁名稱:",
        "ja": "新しいタブ名を入力:",
        "ko": "새 탭 이름 입력:",
        "de": "Neuen Tab-Namen eingeben:",
        "fr": "Nom du nouvel onglet\xa0:",
        "ru": "Введите название новой вкладки:",
        "es": "Introducir nombre de la nueva pestaña:"
    },
    "Enter shell command here...": {
        "zh_CN": "在此输入终端命令行...",
        "zh_TW": "在此輸入終端機指令...",
        "ja": "ここにシェルコマンドを入力...",
        "ko": "여기에 셸 명령을 입력하세요...",
        "de": "Shell-Befehl hier eingeben...",
        "fr": "Entrez la commande shell ici...",
        "ru": "Введите команду оболочки...",
        "es": "Introducir comando de shell aquí..."
    },
    "Enter wildcard pattern (e.g. *.txt):": {
        "zh_CN": "输入通配符匹配式 (例如 *.txt):",
        "zh_TW": "輸入萬用字元式 (例如 *.txt):",
        "ja": "ワイルドカードを入力 (例: *.txt):",
        "ko": "와일드카드 패턴 입력(예: *.txt):",
        "de": "Platzhaltermuster eingeben (z. B. *.txt):",
        "fr": "Modèle générique (par ex. *.txt)\xa0:",
        "ru": "Введите шаблон (например, *.txt):",
        "es": "Patrón comodín (ej. *.txt):"
    },
    "Spl&it File...": {
        "zh_CN": "分割文件(&I)...",
        "zh_TW": "分割檔案(&I)...",
        "ja": "ファイルを分割(&I)…",
        "ko": "파일 분할(&I)...",
        "de": "Datei &aufteilen …",
        "fr": "&Découper le fichier...",
        "ru": "&Разделить файл...",
        "es": "D&ividir archivo..."
    },
    "Com&bine Files...": {
        "zh_CN": "合并文件(&B)...",
        "zh_TW": "合併檔案(&B)...",
        "ja": "ファイルを結合(&B)…",
        "ko": "파일 결합(&B)...",
        "de": "Dateien &zusammenfügen …",
        "fr": "&Concaténer les fichiers...",
        "ru": "&Объединить файлы...",
        "es": "Com&binar archivos..."
    },
    "Target &= Source": {
        "zh_CN": "目标 = 源(&=)",
        "zh_TW": "目的 = 來源(&=)",
        "ja": "ターゲット = ソース(&=)",
        "ko": "대상 = 원본(&=)",
        "de": "Ziel = &Quelle",
        "fr": "Cible &= Source",
        "ru": "Приёмник &= Источник",
        "es": "Destino &= Origen"
    },
    "Swap &Panels": {
        "zh_CN": "交换面板(&P)",
        "zh_TW": "左右面板對調(&P)",
        "ja": "左右パネルを入れ替え(&P)",
        "ko": "패널 위치 바꾸기(&P)",
        "de": "Dateifenster &tauschen",
        "fr": "&Permuter les panneaux",
        "ru": "Поменять &панели местами",
        "es": "&Intercambiar paneles"
    },
    "Syn&chronize dirs...": {
        "zh_CN": "同步文件夹(&C)...",
        "zh_TW": "同步資料夾(&C)...",
        "ja": "ディレクトリの同期(&C)...",
        "ko": "디렉터리 동기화(&C)...",
        "de": "Verzeichnisse &synchronisieren …",
        "fr": "Syn&chroniser les dossiers...",
        "ru": "&Синхронизировать каталоги...",
        "es": "Sin&cronizar carpetas..."
    },
    "Sho&w Occupied Space": {
        "zh_CN": "计算并显示文件夹空间(&W)",
        "zh_TW": "計算並顯示資料夾空間(&W)",
        "ja": "フォルダー占有スペースを表示(&W)",
        "ko": "점유된 폴더 공간 표시(&W)",
        "de": "&Belegten Speicherplatz anzeigen",
        "fr": "Afficher l'espace &occupé",
        "ru": "Показать размеры все&х папок",
        "es": "Mostrar &espacio ocupado"
    },
    "Show &Hidden/System Files": {
        "zh_CN": "显示隐藏/系统文件(&H)",
        "zh_TW": "顯示隱藏/系統檔案(&H)",
        "ja": "隠しファイル・システムファイルを表示(&H)",
        "ko": "숨김/시스템 파일 표시(&H)",
        "de": "&Versteckte und Systemdateien anzeigen",
        "fr": "Afficher les fichiers &cachés et système",
        "ru": "По&казать скрытые/системные файлы",
        "es": "Mostrar archivos oc&ultos y de sistema"
    },
    "Show/Hide &Function Key Buttons": {
        "zh_CN": "显示/隐藏底部功能键条(&F)",
        "zh_TW": "顯示/隱藏底部功能鍵列(&F)",
        "ja": "ファンクションキーバーの表示/非表示(&F)",
        "ko": "기능키 바 표시/숨기기(&F)",
        "de": "&Funktionstastenleiste ein-/ausblenden",
        "fr": "A&fficher/Masquer la barre des touches de fonction",
        "ru": "Показать/скрыть &функциональные клавиши",
        "es": "Mostrar/ocultar barra de teclas de &función"
    },
    "Show/Hide &Toolbar": {
        "zh_CN": "显示/隐藏主工具栏(&T)",
        "zh_TW": "顯示/隱藏主工具列(&T)",
        "ja": "メインツールバーの表示/非表示(&T)",
        "ko": "도구 모음 표시/숨기기(&T)",
        "de": "&Symbolleiste ein-/ausblenden",
        "fr": "Afficher/Masquer la &barre d'outils",
        "ru": "Показать/скрыть &панель инструментов",
        "es": "Mostrar/Ocultar &barra de herramientas"
    },
    "Show vertical toolbar between file panels. Requires restarting ATBCmder to take effect.": {
        "zh_CN": "在双面板之间显示垂直工具栏。重启 ATBCmder 后生效。",
        "zh_TW": "在雙面板之間顯示垂直工具列。重啟 ATBCmder 後生效。",
        "ja": "左右のファイルパネル間に垂直ツールバーを表示します。変更は ATBCmder 再起動後に反映されます。",
        "ko": "파일 패널 사이에 세로 도구 모음을 표시합니다. 적용하려면 ATBCmder를 다시 시작해야 합니다.",
        "de": "Vertikale Symbolleiste zwischen Dateifenstern anzeigen. Erfordert Neustart von ATBCmder.",
        "fr": "Afficher la barre d'outils verticale entre les panneaux. Nécessite le redémarrage d'ATBCmder.",
        "ru": "Показывать вертикальную панель инструментов между панелями. Требуется перезапуск ATBCmder.",
        "es": "Mostrar la barra de herramientas vertical entre paneles. Requiere reiniciar ATBCmder."
    },
    "Switch to &Previous Tab": {
        "zh_CN": "切换到上一个标签页(&P)",
        "zh_TW": "切換至上一個分頁(&P)",
        "ja": "前のタブへ切り替え(&P)",
        "ko": "이전 탭으로 전환(&P)",
        "de": "Zum v&origen Tab wechseln",
        "fr": "Onglet &précédent",
        "ru": "Переключиться на &предыдущую вкладку",
        "es": "Cambiar a la pestaña a&nterior"
    },
    "Switch to Nex&t Tab": {
        "zh_CN": "切换到下一个标签页(&T)",
        "zh_TW": "切換至下一個分頁(&T)",
        "ja": "次のタブへ切り替え(&T)",
        "ko": "다음 탭으로 전환(&T)",
        "de": "Zum n&ächsten Tab wechseln",
        "fr": "Onglet &suivant",
        "ru": "Переключиться на &следующую вкладку",
        "es": "Cambiar a la pestaña siguien&te"
    },
    "Select Matching Extension": {
        "zh_CN": "选择相同扩展名的文件",
        "zh_TW": "選取相同副檔名的檔案",
        "ja": "同一拡張子のファイルを選択",
        "ko": "동일한 확장자의 파일 선택",
        "de": "Dateien mit gleicher Erweiterung markieren",
        "fr": "Sélectionner les fichiers de même extension",
        "ru": "Выделить файлы с тем же расширением",
        "es": "Seleccionar archivos con la misma extensión"
    },
    "Deselect Matching Extension": {
        "zh_CN": "取消选择相同扩展名的文件",
        "zh_TW": "取消選取相同副檔名的檔案",
        "ja": "同一拡張子のファイルの選択を解除",
        "ko": "동일한 확장자의 파일 선택 해제",
        "de": "Dateien mit gleicher Erweiterung demarkieren",
        "fr": "Désélectionner les fichiers de même extension",
        "ru": "Снять выделение с файлов с тем же расширением",
        "es": "Deseleccionar archivos con la misma extensión"
    },
    "Select All with Same Name and E&xtension": {
        "zh_CN": "选择所有同名同扩展名文件(&X)",
        "zh_TW": "選取所有同名同副檔名檔案(&X)",
        "ja": "同名・同一拡張子のファイルをすべて選択(&X)",
        "ko": "이름과 확장자가 같은 파일 모두 선택(&X)",
        "de": "Alle mit gleichem Namen und &Erweiterung markieren",
        "fr": "Sélectionner tout avec le même nom et e&xtension",
        "ru": "Выделить всё с тем же именем и &расширением",
        "es": "Seleccionar todo con el mismo nombre y e&xtensión"
    },
    "Unselect All with Same Name and E&xtension": {
        "zh_CN": "取消选择所有同名同扩展名文件(&X)",
        "zh_TW": "取消選取所有同名同副檔名檔案(&X)",
        "ja": "同名・同一拡張子のファイルの選択をすべて解除(&X)",
        "ko": "이름과 확장자가 같은 파일 모두 선택 해제(&X)",
        "de": "Alle mit gleichem Namen und &Erweiterung demarkieren",
        "fr": "Désélectionner tout avec le même nom et e&xtension",
        "ru": "Снять выделение со всего с тем же именем и &расширением",
        "es": "Deseleccionar todo con el mismo nombre y e&xtensión"
    },
    "Sort by &Extension": {
        "zh_CN": "按扩展名排序(&E)",
        "zh_TW": "依副檔名排序(&E)",
        "ja": "拡張子順にソート(&E)",
        "ko": "확장자순 정렬(&E)",
        "de": "Nach &Erweiterung sortieren",
        "fr": "Trier par &Extension",
        "ru": "Сортировать по рас&ширению",
        "es": "Ordenar por &extensión"
    },
    "Sort by &Attributes": {
        "zh_CN": "按属性排序(&A)",
        "zh_TW": "依屬性排序(&A)",
        "ja": "属性順にソート(&A)",
        "ko": "속성순 정렬(&A)",
        "de": "Nach &Attributen sortieren",
        "fr": "Trier par &Attributs",
        "ru": "Сортировать по &атрибутам",
        "es": "Ordenar por &atributos"
    },
    "Sort by &Date": {
        "zh_CN": "按修改日期排序(&D)",
        "zh_TW": "依修改日期排序(&D)",
        "ja": "日付順にソート(&D)",
        "ko": "수정일순 정렬(&D)",
        "de": "Nach &Datum sortieren",
        "fr": "Trier par &Date",
        "ru": "Сортировать по &дате",
        "es": "Ordenar por &fecha"
    },
    "Sort by &Name": {
        "zh_CN": "按文件名排序(&N)",
        "zh_TW": "依檔案名稱排序(&N)",
        "ja": "名前順にソート(&N)",
        "ko": "이름순 정렬(&N)",
        "de": "Nach &Name sortieren",
        "fr": "Trier par &Nom",
        "ru": "Сортировать по &имени",
        "es": "Ordenar por &nombre"
    },
    "Sort by &Size": {
        "zh_CN": "按文件大小排序(&S)",
        "zh_TW": "依檔案大小排序(&S)",
        "ja": "サイズ順にソート(&S)",
        "ko": "크기순 정렬(&S)",
        "de": "Nach &Größe sortieren",
        "fr": "Trier par &Taille",
        "ru": "Сортировать по &размеру",
        "es": "Ordenar por &tamaño"
    },
    "Directory &Hotlist": {
        "zh_CN": "路径收藏夹(&H)",
        "zh_TW": "常用目錄清單(&H)",
        "ja": "ブックマークディレクトリ(&H)",
        "ko": "자주 찾는 디렉터리(&H)",
        "de": "&Verzeichnisliste (Hotlist)",
        "fr": "Dossiers &favoris",
        "ru": "Список &избранных каталогов",
        "es": "Carpetas &favoritas"
    },
    "Configuration of Directory Hotlist": {
        "zh_CN": "路径收藏夹配置",
        "zh_TW": "常用目錄設定",
        "ja": "ブックマークディレクトリの設定",
        "ko": "자주 찾는 디렉터리 목록 설정",
        "de": "Konfiguration der Verzeichnisliste",
        "fr": "Configuration des dossiers favoris",
        "ru": "Настройка списка избранных каталогов",
        "es": "Configuración de carpetas favoritas"
    },
    "Configuration of Favorite Tabs": {
        "zh_CN": "常用标签页组配置",
        "zh_TW": "常用分頁群組設定",
        "ja": "お気に入りタブセットの設定",
        "ko": "즐겨찾는 탭 그룹 설정",
        "de": "Konfiguration der Favoriten-Tabs",
        "fr": "Configuration des groupes d'onglets favoris",
        "ru": "Настройка избранных наборов вкладок",
        "es": "Configuración de pestañas favoritas"
    },
    "Configuration of File &Associations": {
        "zh_CN": "文件关联配置(&A)",
        "zh_TW": "檔案關聯設定(&A)",
        "ja": "ファイル関連付けの設定(&A)",
        "ko": "파일 연결 프로그램 설정(&A)",
        "de": "Dateityp-Zuordnungen konfigurieren(&A)",
        "fr": "Configuration des associations de fichiers(&A)",
        "ru": "Настройка файловых &ассоциаций",
        "es": "Configuración de asociaciones de archivos(&A)"
    },
    "Configuration of folder tabs": {
        "zh_CN": "文件夹标签页配置",
        "zh_TW": "資料夾分頁設定",
        "ja": "フォルダータブの設定",
        "ko": "폴더 탭 설정",
        "de": "Konfiguration der Ordner-Tabs",
        "fr": "Configuration des onglets",
        "ru": "Настройка вкладок папок",
        "es": "Configuración de pestañas"
    },
    "Configure Directory Hotlist...": {
        "zh_CN": "配置路径收藏夹...",
        "zh_TW": "設定常用目錄清單...",
        "ja": "ブックマークディレクトリの設定...",
        "ko": "자주 찾는 디렉터리 설정...",
        "de": "Verzeichnisliste konfigurieren...",
        "fr": "Configurer les dossiers favoris...",
        "ru": "Настройка списка каталогов...",
        "es": "Configurar carpetas favoritas..."
    },
    "Configure Toolbar...": {
        "zh_CN": "自定义工具栏...",
        "zh_TW": "自訂工具列...",
        "ja": "ツールバーのカスタマイズ...",
        "ko": "도구 모음 설정...",
        "de": "Symbolleiste anpassen...",
        "fr": "Personnaliser la barre d'outils...",
        "ru": "Настроить панель инструментов...",
        "es": "Personalizar barra de herramientas..."
    },
    "Configure an AI provider before using Semantic Filter.": {
        "zh_CN": "使用语义过滤前，请先在偏好设置中配置 AI 服务商。",
        "zh_TW": "使用語意篩選前，請先在偏好設定中配置 AI 服務商。",
        "ja": "セマンティックフィルターを使用する前に、環境設定で AI プロバイダーを設定してください。",
        "ko": "시맨틱 필터를 사용하려면 먼저 환경설정에서 AI 공급자를 설정해야 합니다.",
        "de": "Bitte konfigurieren Sie in den Einstellungen einen KI-Anbieter, bevor Sie den semantischen Filter verwenden.",
        "fr": "Veuillez configurer un fournisseur d'IA dans les préférences avant d'utiliser le filtre sémantique.",
        "ru": "Перед использованием семантического фильтра настройте поставщика AI в настройках.",
        "es": "Configure un proveedor de IA en Preferencias antes de usar el filtro semántico."
    },
    "Set an API key, model, and API base URL in Preferences.": {
        "zh_CN": "请在“偏好设置”中配置 API 密钥、模型与接口地址。",
        "zh_TW": "請在「偏好設定」中設定 API 金鑰、模型與端點網址。",
        "ja": "環境設定で API キー、モデル、および API ベース URL を設定してください。",
        "ko": "환경설정에서 API 키, 모델 및 API 베이스 URL을 설정하세요.",
        "de": "Legen Sie in den Einstellungen API-Schlüssel, Modell und API-Basis-URL fest.",
        "fr": "Définissez une clé d'API, le modèle et l'URL de base dans les Préférences.",
        "ru": "Укажите ключ API, модель и базовый URL в настройках.",
        "es": "Defina una clave de API, modelo y URL base en Preferencias."
    },
    "Semantic Filter only supports local macOS folders": {
        "zh_CN": "语义过滤仅支持本地 macOS 文件夹",
        "zh_TW": "語意篩選僅支援本機 macOS 資料夾",
        "ja": "セマンティックフィルターはローカルの macOS フォルダーでのみ機能します",
        "ko": "시맨틱 필터는 로컬 macOS 폴더만 지원합니다",
        "de": "Semantischer Filter unterstützt nur lokale macOS-Ordner",
        "fr": "Le filtre sémantique ne prend en charge que les dossiers locaux macOS",
        "ru": "Семантический фильтр поддерживает только локальные папки macOS",
        "es": "El filtro semántico solo admite carpetas locales de macOS"
    },
    "Describe files to find...": {
        "zh_CN": "描述你要寻找的文件...",
        "zh_TW": "描述您要尋找的檔案...",
        "ja": "探したいファイルの特徴を入力...",
        "ko": "찾을 파일의 내용을 설명하세요...",
        "de": "Zu suchende Dateien beschreiben...",
        "fr": "Décrivez les fichiers à trouver...",
        "ru": "Опишите искомые файлы...",
        "es": "Describa los archivos a buscar..."
    },
    "Character encoding (Click to reopen or save with encoding)": {
        "zh_CN": "字符编码 (点击重新打开或以此编码保存)",
        "zh_TW": "字元編碼 (按一下以重新開啟或儲存)",
        "ja": "文字コード (クリックで再読み込みまたはエンコード保存)",
        "ko": "문자 인코딩 (클릭하여 다시 열기 또는 저장)",
        "de": "Zeichenkodierung (Klicken zum erneuten Öffnen oder Speichern)",
        "fr": "Encodage des caractères (cliquer pour rouvrir ou enregistrer)",
        "ru": "Кодировка символов (нажмите, чтобы открыть снова или сохранить)",
        "es": "Codificación de caracteres (clic para reabrir o guardar)"
    },
    "File character encoding (Click to change)": {
        "zh_CN": "文件字符编码 (点击修改)",
        "zh_TW": "檔案字元編碼 (按一下以變更)",
        "ja": "ファイルの文字コード (クリックで変更)",
        "ko": "파일 문자 인코딩 (클릭하여 변경)",
        "de": "Datei-Zeichenkodierung (Klicken zum Ändern)",
        "fr": "Encodage du fichier (cliquer pour modifier)",
        "ru": "Кодировка файла (нажмите для изменения)",
        "es": "Codificación del archivo (clic para cambiar)"
    },
    "Line ending format (Click to change)": {
        "zh_CN": "换行符格式 (点击修改)",
        "zh_TW": "換行符號格式 (按一下以變更)",
        "ja": "改行コード (クリックで変更)",
        "ko": "줄 바꿈 형식 (클릭하여 변경)",
        "de": "Zeilenumbruch-Format (Klicken zum Ändern)",
        "fr": "Format de fin de ligne (cliquer pour modifier)",
        "ru": "Символ окончания строки (нажмите для изменения)",
        "es": "Formato de fin de línea (clic para cambiar)"
    },
    "System Status (Click for details)": {
        "zh_CN": "系统状态 (点击查看详情)",
        "zh_TW": "系統狀態 (按一下以檢視詳細資訊)",
        "ja": "システムステータス (クリックで詳細表示)",
        "ko": "시스템 상태 (클릭하여 세부정보 확인)",
        "de": "Systemstatus (Klicken für Details)",
        "fr": "État du système (cliquer pour les détails)",
        "ru": "Состояние системы (нажмите для подробностей)",
        "es": "Estado del sistema (clic para ver detalles)"
    },
    "Trial Expired — Click to buy license": {
        "zh_CN": "试用已过期 — 点击购买授权",
        "zh_TW": "試用期已結束 — 按一下以購買授權",
        "ja": "試用期限切れ — クリックしてライセンスを購入",
        "ko": "체험판 만료 — 라이선스 구매 클릭",
        "de": "Testzeit abgelaufen – Klicken zum Erwerben einer Lizenz",
        "fr": "Essai expiré — Cliquer pour acheter une licence",
        "ru": "Пробный период истёк — нажмите для покупки лицензии",
        "es": "Prueba caducada — Clic para comprar licencia"
    },
    "Trial Period — Click to buy or manage license": {
        "zh_CN": "试用期中 — 点击购买或管理授权",
        "zh_TW": "試用體驗中 — 按一下以購買或管理授權",
        "ja": "試用期間中 — クリックしてライセンスの購入・管理",
        "ko": "체험 기간 — 라이선스 구매 또는 관리 클릭",
        "de": "Testphase – Klicken zum Kaufen oder Verwalten der Lizenz",
        "fr": "Période d’essai — Cliquer pour acheter ou gérer la licence",
        "ru": "Пробный период — нажмите для покупки или управления лицензией",
        "es": "Período de prueba — Clic para comprar o gestionar licencia"
    },
    "ATBCmder Pro (Lifetime License) — Click to view": {
        "zh_CN": "ATBCmder Pro (终身授权) — 点击查看",
        "zh_TW": "ATBCmder Pro (終身授權) — 按一下以檢視",
        "ja": "ATBCmder Pro (永久ライセンス) — クリックして確認",
        "ko": "ATBCmder Pro (평생 라이선스) — 클릭하여 세부정보 확인",
        "de": "ATBCmder Pro (Lebenslange Lizenz) – Klicken zum Anzeigen",
        "fr": "ATBCmder Pro (licence à vie) — Cliquer pour voir",
        "ru": "ATBCmder Pro (бессрочная лицензия) — нажмите для просмотра",
        "es": "ATBCmder Pro (licencia de por vida) — Clic para ver"
    },
    "Grant Filesystem Access": {
        "zh_CN": "授予完全磁盘访问权限",
        "zh_TW": "授與完整磁碟取用權限",
        "ja": "フルディスクアクセス権限を許可",
        "ko": "전체 디스크 접근 권한 부여",
        "de": "Festplattenvollzugriff gewähren",
        "fr": "Accorder l'accès complet au disque",
        "ru": "Предоставить полный доступ к диску",
        "es": "Conceder acceso total al disco"
    },
    "⚠ Full Disk Access not granted. Some folders may be inaccessible. Go to Tools → Grant Filesystem Access… to fix this.": {
        "zh_CN": "⚠ 未授予完全磁盘访问权限，部分系统与用户文件夹可能无法读取。请前往 工具 → 授予完全磁盘访问权限… 进行授权。",
        "zh_TW": "⚠ 尚未授與完整磁碟取用權限，部分系統與個人資料夾可能無法存取。請前往 工具 → 授與完整磁碟取用權限… 進行授權。",
        "ja": "⚠ フルディスクアクセスが許可されていないため、一部のフォルダーにアクセスできません。[ツール] → [フルディスクアクセス権限を許可…] から設定してください。",
        "ko": "⚠ 전체 디스크 접근 권한이 없습니다. 일부 폴더를 읽지 못할 수 있습니다. [도구] → [전체 디스크 접근 권한 부여…]에서 설정하세요.",
        "de": "⚠ Festplattenvollzugriff nicht erteilt. Einige Ordner sind möglicherweise nicht zugänglich. Gehen Sie zu Werkzeuge → Festplattenvollzugriff gewähren…, um dies zu beheben.",
        "fr": "⚠ Accès complet au disque non accordé. Certains dossiers peuvent être inaccessibles. Allez dans Outils → Accorder l'accès complet au disque… pour régler cela.",
        "ru": "⚠ Полный доступ к диску не предоставлен. Некоторые папки могут быть недоступны. Перейдите в меню Инструменты → Предоставить полный доступ к диску…",
        "es": "⚠ Acceso total al disco no concedido. Algunas carpetas pueden ser inaccesibles. Vaya a Herramientas → Conceder acceso total al disco… para solucionarlo."
    },
    'The volume does not have a Trash (recycle bin).\n\n"%s" will be permanently deleted and cannot be recovered.\n\nDo you want to permanently delete this item?': {
        "zh_CN": '当前磁盘卷没有废纸篓/回收站。\n\n“%s” 将被永久删除且无法恢复。\n\n确定要永久删除此项目吗？',
        "zh_TW": '此磁碟區不支援垃圾桶/資源回收筒。\n\n「%s」將被永久刪除且無法復原。\n\n確定要永久刪除此項目嗎？',
        "ja": 'このボリュームにはゴミ箱がありません。\n\n"%s" は完全に削除され、復元できなくなります。\n\nこの項目を完全に削除してもよろしいですか？',
        "ko": '이 볼륨에는 휴지통이 없습니다.\n\n"%s" 항목이 영구적으로 삭제되며 복구할 수 없습니다.\n\n이 항목을 영구 삭제하시겠습니까?',
        "de": 'Dieses Volume verfügt über keinen Papierkorb.\n\n"%s" wird dauerhaft gelöscht und kann nicht wiederhergestellt werden.\n\nMöchten Sie dieses Element endgültig löschen?',
        "fr": 'Ce volume ne dispose pas d’une corbeille.\n\n"%s" sera définitivement supprimé et ne pourra pas être récupéré.\n\nVoulez-vous supprimer définitivement cet élément\xa0?',
        "ru": 'На этом томе нет корзины.\n\n«%s» будет удалён безвозвратно без возможности восстановления.\n\nВы действительно хотите удалить этот объект?',
        "es": 'Este volumen no tiene papelera de reciclaje.\n\n"%s" se eliminará de forma permanente y no podrá recuperarse.\n\n¿Desea eliminar este elemento permanentemente?'
    },
    "Please select files to rename first.": {
        "zh_CN": "请先选择需要重命名的文件。",
        "zh_TW": "請先選取需要重新命名的檔案。",
        "ja": "まずリネーム対象のファイルを選択してください。",
        "ko": "이름을 변경할 파일을 먼저 선택하세요.",
        "de": "Bitte wählen Sie zuerst Dateien zum Umbenennen aus.",
        "fr": "Veuillez d’abord sélectionner des fichiers à renommer.",
        "ru": "Сначала выберите файлы для переименования.",
        "es": "Por favor, seleccione primero los archivos para renombrar."
    },
    "Please select two files to compare (one in each panel, or two in the active panel).": {
        "zh_CN": "请选择两个需要对比的文件（可在左右面板各选一个，或在当前面板中选中两个）。",
        "zh_TW": "請選取兩個需要比對的檔案（可在左右面板各選一個，或在目前面板選中兩個）。",
        "ja": "比較する2つのファイルを選択してください (左右のパネルで各1つ、またはアクティブパネルで2つ)。",
        "ko": "비교할 파일 2개를 선택하세요 (각 패널에서 하나씩, 또는 활성 패널에서 2개).",
        "de": "Bitte wählen Sie zwei Dateien zum Vergleichen aus (eine in jedem Panel oder zwei im aktiven Panel).",
        "fr": "Veuillez sélectionner deux fichiers à comparer (un dans chaque panneau, ou deux dans le panneau actif).",
        "ru": "Выберите два файла для сравнения (по одному в каждой панели или два в активной).",
        "es": "Seleccione dos archivos para comparar (uno en cada panel o dos en el panel activo)."
    },
    "Network &Disconnect": {
        "zh_CN": "断开网络驱动器(&D)",
        "zh_TW": "中斷網路連線(&D)",
        "ja": "ネットワーク切断(&D)",
        "ko": "네트워크 연결 끊기(&D)",
        "de": "Netzwerk trennen(&D)",
        "fr": "&Déconnecter le réseau",
        "ru": "От&ключить сетевой диск",
        "es": "&Desconectar red"
    },
    "Network Disconnect": {
        "zh_CN": "断开网络驱动器",
        "zh_TW": "中斷網路連線",
        "ja": "ネットワーク切断",
        "ko": "네트워크 연결 끊기",
        "de": "Netzwerk trennen",
        "fr": "Déconnecter le réseau",
        "ru": "Отключить сетевой диск",
        "es": "Desconectar red"
    },
    "Network VFS": {
        "zh_CN": "网络虚拟文件系统 (Network VFS)",
        "zh_TW": "網路虛擬檔案系統 (Network VFS)",
        "ja": "ネットワーク VFS",
        "ko": "네트워크 VFS",
        "de": "Netzwerk-VFS",
        "fr": "VFS Réseau",
        "ru": "Сетевая VFS",
        "es": "VFS de red"
    },
    "WebDAV VFS": {
        "zh_CN": "WebDAV 虚拟文件系统",
        "zh_TW": "WebDAV 虛擬檔案系統",
        "ja": "WebDAV VFS",
        "ko": "WebDAV VFS",
        "de": "WebDAV-VFS",
        "fr": "VFS WebDAV",
        "ru": "VFS WebDAV",
        "es": "VFS WebDAV"
    },
    "SMB VFS": {
        "zh_CN": "SMB 虚拟文件系统",
        "zh_TW": "SMB 虛擬檔案系統",
        "ja": "SMB VFS",
        "ko": "SMB VFS",
        "de": "SMB-VFS",
        "fr": "VFS SMB",
        "ru": "VFS SMB",
        "es": "VFS SMB"
    },
    "Virtual Filesystems": {
        "zh_CN": "虚拟文件系统 (VFS)",
        "zh_TW": "虛擬檔案系統 (VFS)",
        "ja": "仮想ファイルシステム (VFS)",
        "ko": "가상 파일 시스템 (VFS)",
        "de": "Virtuelle Dateisysteme (VFS)",
        "fr": "Systèmes de fichiers virtuels (VFS)",
        "ru": "Виртуальные файловые системы (VFS)",
        "es": "Sistemas de archivos virtuales (VFS)"
    },
    "Read-only archive VFS": {
        "zh_CN": "只读压缩包虚拟文件系统",
        "zh_TW": "唯讀壓縮檔虛擬檔案系統",
        "ja": "読み取り専用アーカイブ VFS",
        "ko": "읽기 전용 압축파일 VFS",
        "de": "Schreibgeschütztes Archiv-VFS",
        "fr": "VFS d'archive en lecture seule",
        "ru": "VFS архивов только для чтения",
        "es": "VFS de archivos comprimidos de solo lectura"
    },
    "Open &Folder in a New Tab": {
        "zh_CN": "在新标签页中打开文件夹(&F)",
        "zh_TW": "在新分頁中開啟資料夾(&F)",
        "ja": "新規タブでフォルダーを開く(&F)",
        "ko": "새 탭에서 폴더 열기(&F)",
        "de": "Ordner in neuem Tab &öffnen",
        "fr": "&Ouvrir le dossier dans un nouvel onglet",
        "ru": "Открыть папку в &новой вкладке",
        "es": "Abrir &carpeta en una pestaña nueva"
    },
    "Favorite Tabs": {
        "zh_CN": "常用标签页组",
        "zh_TW": "常用分頁組",
        "ja": "お気に入りタブセット",
        "ko": "즐겨찾기 탭 목록",
        "de": "Favoriten-Tabs",
        "fr": "Groupes d'onglets favoris",
        "ru": "Избранные вкладки",
        "es": "Pestañas favoritas"
    },
    "Load tabs from Favorite Tabs": {
        "zh_CN": "从收藏列表中加载标签页组",
        "zh_TW": "從常用清單載入分頁組",
        "ja": "お気に入りからタブセットを読み込む",
        "ko": "즐겨찾기에서 탭 목록 불러오기",
        "de": "Tabs aus Favoriten laden",
        "fr": "Charger des onglets depuis les favoris",
        "ru": "Загрузить набор из избранных вкладок",
        "es": "Cargar pestañas desde favoritos"
    },
    "Save current tabs to a New Favorite Tabs": {
        "zh_CN": "将当前所有标签页保存为新收藏组",
        "zh_TW": "將目前分頁儲存為新常用組",
        "ja": "現在のタブ構成を新規お気に入りに保存",
        "ko": "현재 탭들을 새 즐겨찾기로 저장",
        "de": "Aktuelle Tabs als neue Favoriten speichern",
        "fr": "Enregistrer les onglets actifs dans un nouveau groupe favori",
        "ru": "Сохранить текущие вкладки в новый избранный набор",
        "es": "Guardar pestañas actuales como nuevo favorito"
    },
    "Reload the last Favorite Tabs loaded": {
        "zh_CN": "重新加载上次使用的标签页组",
        "zh_TW": "重新載入上次使用的分頁組",
        "ja": "前回読み込んだお気に入りタブを再読み込み",
        "ko": "마지막으로 불러온 즐겨찾기 탭 다시 불러오기",
        "de": "Zuletzt geladene Favoriten-Tabs neu laden",
        "fr": "Recharger le dernier groupe d'onglets favori",
        "ru": "Перезагрузить последний загруженный набор вкладок",
        "es": "Recargar el último conjunto de pestañas favoritas"
    },
    "Resave on the last Favorite Tabs loaded": {
        "zh_CN": "覆盖保存至上次使用的标签页组",
        "zh_TW": "覆寫儲存至上次使用的分頁組",
        "ja": "前回読み込んだお気に入りタブに上書き保存",
        "ko": "마지막으로 불러온 즐겨찾기 탭에 덮어쓰기 저장",
        "de": "Zuletzt geladene Favoriten-Tabs überschreiben",
        "fr": "Réenregistrer dans le dernier groupe d'onglets favori",
        "ru": "Пересохранить в последний загруженный набор вкладок",
        "es": "Volver a guardar en las últimas pestañas favoritas"
    },
    "Test Archive": {
        "zh_CN": "测试压缩包完整性",
        "zh_TW": "測試壓縮檔完整性",
        "ja": "アーカイブの整合性をテスト",
        "ko": "압축 파일 무결성 테스트",
        "de": "Archiv testen",
        "fr": "Tester l'intégrité de l'archive",
        "ru": "Тестировать архив",
        "es": "Probar archivo"
    },
    "Archive test passed for:\n%s": {
        "zh_CN": "压缩包测试通过：\n%s",
        "zh_TW": "壓縮檔測試通過：\n%s",
        "ja": "アーカイブテストに合格しました：\n%s",
        "ko": "압축 파일 테스트 통과:\n%s",
        "de": "Archivtest erfolgreich für:\n%s",
        "fr": "Le test de l'archive a réussi pour\xa0:\n%s",
        "ru": "Тестирование архива успешно завершено для:\n%s",
        "es": "Prueba de archivo superada para:\n%s"
    },
    "Archive test FAILED for:\n%s": {
        "zh_CN": "压缩包测试失败：\n%s",
        "zh_TW": "壓縮檔測試失敗：\n%s",
        "ja": "アーカイブテストに失敗しました：\n%s",
        "ko": "압축 파일 테스트 실패:\n%s",
        "de": "Archivtest fehlgeschlagen für:\n%s",
        "fr": "Échec du test de l'archive pour\xa0:\n%s",
        "ru": "Тестирование архива завершилось с ошибкой для:\n%s",
        "es": "Error en la prueba del archivo para:\n%s"
    },
    "Cannot test archive:\n%s\n\n%s": {
        "zh_CN": "无法测试压缩包：\n%s\n\n%s",
        "zh_TW": "無法測試壓縮檔：\n%s\n\n%s",
        "ja": "アーカイブをテストできません：\n%s\n\n%s",
        "ko": "아카이브를 테스트할 수 없습니다:\n%s\n\n%s",
        "de": "Archiv kann nicht getestet werden:\n%s\n\n%s",
        "fr": "Impossible de tester l'archive\xa0:\n%s\n\n%s",
        "ru": "Не удалось протестировать архив:\n%s\n\n%s",
        "es": "No se puede probar el archivo:\n%s\n\n%s"
    },
    "Editor": {
        "zh_CN": "文本编辑器",
        "zh_TW": "文字編輯器",
        "ja": "テキストエディタ",
        "ko": "텍스트 편집기",
        "de": "Texteditor",
        "fr": "Éditeur de texte",
        "ru": "Текстовый редактор",
        "es": "Editor de texto"
    },
    "local rules": {
        "zh_CN": "本地规则",
        "zh_TW": "本機規則",
        "ja": "ローカルルール",
        "ko": "로컬 규칙",
        "de": "Lokale Regeln",
        "fr": "Règles locales",
        "ru": "Локальные правила",
        "es": "Reglas locales"
    },
    "Tooltip": {
        "zh_CN": "提示信息",
        "zh_TW": "工具提示",
        "ja": "ツールチップ",
        "ko": "도구 설명",
        "de": "Tooltip",
        "fr": "Info-bulle",
        "ru": "Всплывающая подсказка",
        "es": "Descripción emergente"
    }
}

tier1 = ["zh_CN", "zh_TW", "ja", "ko", "de", "fr", "ru", "es"]

def main():
    print(f"Applying {len(M1_POLISHED)} polished Module 1 terms across 8 Tier-1 languages...")
    
    # 1. Update PO files
    for lang in tier1:
        po_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.po"
        po = polib.pofile(str(po_path))
        count = 0
        for msgid, translations in M1_POLISHED.items():
            if lang in translations:
                target_str = translations[lang]
                # Validate placeholders
                valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
                if not valid:
                    print(f"ERROR: Placeholder mismatch for [{lang}] {msgid} -> {target_str}")
                    sys.exit(1)
                entry = po.find(msgid)
                if entry:
                    if entry.msgstr != safe_str:
                        entry.msgstr = safe_str
                        count += 1
                else:
                    new_e = polib.POEntry(msgid=msgid, msgstr=safe_str)
                    po.append(new_e)
                    count += 1
        po.save(str(po_path))
        print(f"[{lang}] Updated {count} entries in {po_path.name}")
        
        # Compile MO
        mo_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.mo"
        compile_po_to_mo(po_path, mo_path)
        print(f"[{lang}] Compiled {mo_path.name}")

    # 2. Update CURATED_TRANSLATIONS in glossary_data.py
    for msgid, translations in M1_POLISHED.items():
        for lang, target_str in translations.items():
            valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
            if valid and lang in CURATED_TRANSLATIONS:
                CURATED_TRANSLATIONS[lang][msgid] = safe_str

    # Write back glossary_data.py
    glossary_path = REPO_ROOT / "scripts/glossary_data.py"
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write('"""\nCurated terminology and polished native translations for ATBCmder.\n"""\nfrom __future__ import annotations\n\n')
        f.write(f"CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {repr(CURATED_TRANSLATIONS)}\n")
    print("Successfully updated scripts/glossary_data.py with new curated terms.")

if __name__ == "__main__":
    main()
