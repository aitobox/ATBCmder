#!/usr/bin/env python3
"""
Generate and apply Module 5 translations:
Preferences/Options pages, Tutorial & Onboarding, Confirmations,
AI settings, File associations, Logging, and System format strings.
"""
import sys
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo
from scripts.sync_all_translations import validate_and_fix_placeholders
from scripts.glossary_data import CURATED_TRANSLATIONS

tier1 = ["zh_CN", "zh_TW", "ja", "ko", "de", "fr", "ru", "es"]

M5_POLISHED = {
    # Configure Pages & Options Navigation
    "Configure Button Bar": {
        "zh_CN": "配置按钮栏",
        "zh_TW": "設定按鈕列",
        "ja": "ボタンバーの設定",
        "ko": "버튼 모음 설정",
        "de": "Schaltflächenleiste konfigurieren",
        "fr": "Configurer la barre de boutons",
        "ru": "Настроить панель кнопок",
        "es": "Configurar barra de botones"
    },
    "Configure Colors": {
        "zh_CN": "配置颜色",
        "zh_TW": "設定顏色",
        "ja": "色の設定",
        "ko": "색상 설정",
        "de": "Farben konfigurieren",
        "fr": "Configurer les couleurs",
        "ru": "Настроить цвета",
        "es": "Configurar colores"
    },
    "Configure Custom Columns": {
        "zh_CN": "配置自定义列",
        "zh_TW": "設定自訂欄位",
        "ja": "カスタム列の設定",
        "ko": "사용자 정의 열 설정",
        "de": "Benutzerdefinierte Spalten konfigurieren",
        "fr": "Configurer les colonnes personnalisées",
        "ru": "Настроить пользовательские колонки",
        "es": "Configurar columnas personalizadas"
    },
    "Configure Directory Hotlist": {
        "zh_CN": "配置路径收藏夹",
        "zh_TW": "設定常用路徑清單",
        "ja": "ディレクトリホットリストの設定",
        "ko": "디렉터리 단축 목록 설정",
        "de": "Verzeichnis-Hotlist konfigurieren",
        "fr": "Configurer les répertoires favoris",
        "ru": "Настроить список каталогов",
        "es": "Configurar lista de directorios favoritos"
    },
    "Configure directory hotlist": {
        "zh_CN": "配置路径收藏夹",
        "zh_TW": "設定常用路徑清單",
        "ja": "ディレクトリホットリストの設定",
        "ko": "디렉터리 단축 목록 설정",
        "de": "Verzeichnis-Hotlist konfigurieren",
        "fr": "Configurer les répertoires favoris",
        "ru": "Настроить список каталогов",
        "es": "Configurar lista de directorios favoritos"
    },
    "Configure Directory Sorting": {
        "zh_CN": "配置目录排序",
        "zh_TW": "設定目錄排序",
        "ja": "ディレクトリの並べ替え設定",
        "ko": "디렉터리 정렬 설정",
        "de": "Verzeichnissortierung konfigurieren",
        "fr": "Configurer le tri des répertoires",
        "ru": "Настроить сортировку каталогов",
        "es": "Configurar ordenación de directorios"
    },
    "Configure Editor": {
        "zh_CN": "配置编辑器",
        "zh_TW": "設定編輯器",
        "ja": "エディタの設定",
        "ko": "편집기 설정",
        "de": "Editor konfigurieren",
        "fr": "Configurer l'éditeur",
        "ru": "Настроить редактор",
        "es": "Configurar editor"
    },
    "Configure Favorites": {
        "zh_CN": "配置收藏夹",
        "zh_TW": "設定我的最愛",
        "ja": "お気に入りの設定",
        "ko": "즐겨찾기 설정",
        "de": "Favoriten konfigurieren",
        "fr": "Configurer les favoris",
        "ru": "Настроить избранное",
        "es": "Configurar favoritos"
    },
    "Configure File Associations": {
        "zh_CN": "配置文件关联",
        "zh_TW": "設定檔案關聯",
        "ja": "ファイルの関連付けを設定",
        "ko": "파일 연결 설정",
        "de": "Dateiverknüpfungen konfigurieren",
        "fr": "Configurer les associations de fichiers",
        "ru": "Настроить ассоциации файлов",
        "es": "Configurar asociaciones de archivos"
    },
    "Configure File Hotlist": {
        "zh_CN": "配置文件收藏夹",
        "zh_TW": "設定常用檔案清單",
        "ja": "ファイルホットリストの設定",
        "ko": "파일 단축 목록 설정",
        "de": "Datei-Hotlist konfigurieren",
        "fr": "Configurer les fichiers favoris",
        "ru": "Настроить список файлов",
        "es": "Configurar lista de archivos favoritos"
    },
    "Configure File Name Colors": {
        "zh_CN": "配置文件名颜色",
        "zh_TW": "設定檔名顏色",
        "ja": "ファイル名の色設定",
        "ko": "파일 이름 색상 설정",
        "de": "Dateinamen-Farben konfigurieren",
        "fr": "Configurer les couleurs des noms de fichiers",
        "ru": "Настроить цвета имен файлов",
        "es": "Configurar colores de nombres de archivos"
    },
    "Configure File Operations": {
        "zh_CN": "配置文件操作",
        "zh_TW": "設定檔案操作",
        "ja": "ファイル操作の設定",
        "ko": "파일 작업 설정",
        "de": "Dateioperationen konfigurieren",
        "fr": "Configurer les opérations de fichiers",
        "ru": "Настроить файловые операции",
        "es": "Configurar operaciones de archivo"
    },
    "Configure Fonts": {
        "zh_CN": "配置字体",
        "zh_TW": "設定字型",
        "ja": "フォントの設定",
        "ko": "글꼴 설정",
        "de": "Schriftarten konfigurieren",
        "fr": "Configurer les polices",
        "ru": "Настроить шрифты",
        "es": "Configurar fuentes"
    },
    "Configure Hotkeys": {
        "zh_CN": "配置快捷键",
        "zh_TW": "設定快速鍵",
        "ja": "ホットキーの設定",
        "ko": "단축키 설정",
        "de": "Hotkeys konfigurieren",
        "fr": "Configurer les raccourcis clavier",
        "ru": "Настроить горячие клавиши",
        "es": "Configurar atajos de teclado"
    },
    "Configure Icons": {
        "zh_CN": "配置图标",
        "zh_TW": "設定圖示",
        "ja": "アイコンの設定",
        "ko": "아이콘 설정",
        "de": "Symbole konfigurieren",
        "fr": "Configurer les icônes",
        "ru": "Настроить значки",
        "es": "Configurar iconos"
    },
    "Configure Ignore List": {
        "zh_CN": "配置忽略列表",
        "zh_TW": "設定忽略清單",
        "ja": "無視リストの設定",
        "ko": "무시 목록 설정",
        "de": "Ignorierliste konfigurieren",
        "fr": "Configurer la liste d'exclusion",
        "ru": "Настроить список игнорирования",
        "es": "Configurar lista de ignorados"
    },
    "Configure Language": {
        "zh_CN": "配置语言",
        "zh_TW": "設定語言",
        "ja": "言語の設定",
        "ko": "언어 설정",
        "de": "Sprache konfigurieren",
        "fr": "Configurer la langue",
        "ru": "Настроить язык",
        "es": "Configurar idioma"
    },
    "Configure Layout": {
        "zh_CN": "配置布局",
        "zh_TW": "設定版面配置",
        "ja": "レイアウトの設定",
        "ko": "레이아웃 설정",
        "de": "Layout konfigurieren",
        "fr": "Configurer la disposition",
        "ru": "Настроить компоновку",
        "es": "Configurar diseño"
    },
    "Configure Left Panel": {
        "zh_CN": "配置左侧面板",
        "zh_TW": "設定左側面板",
        "ja": "左パネルの設定",
        "ko": "왼쪽 패널 설정",
        "de": "Linkes Panel konfigurieren",
        "fr": "Configurer le panneau gauche",
        "ru": "Настроить левую панель",
        "es": "Configurar panel izquierdo"
    },
    "Configure Right Panel": {
        "zh_CN": "配置右侧面板",
        "zh_TW": "設定右側面板",
        "ja": "右パネルの設定",
        "ko": "오른쪽 패널 설정",
        "de": "Rechtes Panel konfigurieren",
        "fr": "Configurer le panneau droit",
        "ru": "Настроить правую панель",
        "es": "Configurar panel derecho"
    },
    "Configure Menu": {
        "zh_CN": "配置菜单",
        "zh_TW": "設定選單",
        "ja": "メニューの設定",
        "ko": "메뉴 설정",
        "de": "Menü konfigurieren",
        "fr": "Configurer le menu",
        "ru": "Настроить меню",
        "es": "Configurar menú"
    },
    "Configure Miscellaneous Options": {
        "zh_CN": "配置其他选项",
        "zh_TW": "設定其他選項",
        "ja": "その他のオプション設定",
        "ko": "기타 옵션 설정",
        "de": "Verschiedene Optionen konfigurieren",
        "fr": "Configurer les options diverses",
        "ru": "Настроить прочие параметры",
        "es": "Configurar opciones varias"
    },
    "Configure Packer Plugins": {
        "zh_CN": "配置压缩插件",
        "zh_TW": "設定壓縮外掛模組",
        "ja": "圧縮プラグインの設定",
        "ko": "압축 플러그인 설정",
        "de": "Packer-Plugins konfigurieren",
        "fr": "Configurer les plugins de compression",
        "ru": "Настроить плагины архиваторов",
        "es": "Configurar plugins de compresión"
    },
    "Configure Panels": {
        "zh_CN": "配置双面板",
        "zh_TW": "設定雙面板",
        "ja": "ファイルパネルの設定",
        "ko": "패널 설정",
        "de": "Dateipanels konfigurieren",
        "fr": "Configurer les panneaux",
        "ru": "Настроить панели",
        "es": "Configurar paneles"
    },
    "Configure Plugins": {
        "zh_CN": "配置插件",
        "zh_TW": "設定外掛模組",
        "ja": "プラグインの設定",
        "ko": "플러그인 설정",
        "de": "Plugins konfigurieren",
        "fr": "Configurer les plugins",
        "ru": "Настроить плагины",
        "es": "Configurar plugins"
    },
    "Configure Preview": {
        "zh_CN": "配置预览",
        "zh_TW": "設定預覽",
        "ja": "プレビューの設定",
        "ko": "미리보기 설정",
        "de": "Vorschau konfigurieren",
        "fr": "Configurer l'aperçu",
        "ru": "Настроить предпросмотр",
        "es": "Configurar vista previa"
    },
    "Configure Tabs": {
        "zh_CN": "配置标签页",
        "zh_TW": "設定標籤頁",
        "ja": "タブの設定",
        "ko": "탭 설정",
        "de": "Tabs konfigurieren",
        "fr": "Configurer les onglets",
        "ru": "Настроить вкладки",
        "es": "Configurar pestañas"
    },
    "Configure Terminal": {
        "zh_CN": "配置终端",
        "zh_TW": "設定終端機",
        "ja": "ターミナルの設定",
        "ko": "터미널 설정",
        "de": "Terminal konfigurieren",
        "fr": "Configurer le terminal",
        "ru": "Настроить терминал",
        "es": "Configurar terminal"
    },
    "Configure Toolbar": {
        "zh_CN": "配置工具栏",
        "zh_TW": "設定工具列",
        "ja": "ツールバーの設定",
        "ko": "도구 모음 설정",
        "de": "Symbolleiste konfigurieren",
        "fr": "Configurer la barre d'outils",
        "ru": "Настроить панель инструментов",
        "es": "Configurar barra de herramientas"
    },
    "Configure Tree View": {
        "zh_CN": "配置树状视图",
        "zh_TW": "設定樹狀檢視",
        "ja": "ツリー表示の設定",
        "ko": "트리 보기 설정",
        "de": "Strukturansicht konfigurieren",
        "fr": "Configurer la vue arborescente",
        "ru": "Настроить древовидный вид",
        "es": "Configurar vista en árbol"
    },
    "Configure View Options": {
        "zh_CN": "配置视图选项",
        "zh_TW": "設定檢視選項",
        "ja": "表示オプションの設定",
        "ko": "보기 옵션 설정",
        "de": "Ansichtsoptionen konfigurieren",
        "fr": "Configurer les options d'affichage",
        "ru": "Настроить параметры вида",
        "es": "Configurar opciones de visualización"
    },
    "Configure Viewer": {
        "zh_CN": "配置查看器",
        "zh_TW": "設定檢視器",
        "ja": "ビューアの設定",
        "ko": "뷰어 설정",
        "de": "Betrachter konfigurieren",
        "fr": "Configurer le visualiseur",
        "ru": "Настроить просмотрщик",
        "es": "Configurar visor"
    },

    # Hotlist & Bookmarks
    "Add Current Directory to Hotlist": {
        "zh_CN": "添加当前目录到路径收藏夹",
        "zh_TW": "新增目前目錄至常用清單",
        "ja": "現在のディレクトリをホットリストに追加",
        "ko": "현재 디렉터리를 단축 목록에 추가",
        "de": "Aktuelles Verzeichnis zur Hotlist hinzufügen",
        "fr": "Ajouter le répertoire actuel aux favoris",
        "ru": "Добавить текущий каталог в список",
        "es": "Añadir directorio actual a favoritos"
    },
    "Add to Directory Hotlist": {
        "zh_CN": "添加到路径收藏夹",
        "zh_TW": "新增至常用路徑清單",
        "ja": "ディレクトリホットリストに追加",
        "ko": "디렉터리 단축 목록에 추가",
        "de": "Zur Verzeichnis-Hotlist hinzufügen",
        "fr": "Ajouter aux répertoires favoris",
        "ru": "Добавить в список каталогов",
        "es": "Añadir a directorios favoritos"
    },
    "Add target panel to hotlist entries": {
        "zh_CN": "将目标面板路径添加到收藏夹项",
        "zh_TW": "將目標面板路徑新增至常用項目",
        "ja": "ターゲットパネルをホットリスト項目に追加",
        "ko": "대상 패널 경로를 단축 항목에 추가",
        "de": "Ziel-Panel zu Hotlist-Einträgen hinzufügen",
        "fr": "Ajouter le panneau cible aux entrées des favoris",
        "ru": "Добавлять путь целевой панели в записи списка",
        "es": "Añadir panel de destino a las entradas de favoritos"
    },
    "Directory Bookmarks (Hotlist)": {
        "zh_CN": "路径收藏夹",
        "zh_TW": "常用路徑清單",
        "ja": "ディレクトリのブックマーク (ホットリスト)",
        "ko": "디렉터리 책갈피 (단축 목록)",
        "de": "Verzeichnis-Lesezeichen (Hotlist)",
        "fr": "Signets de répertoires (favoris)",
        "ru": "Закладки каталогов (список быстрого перехода)",
        "es": "Marcadores de directorio (lista rápida)"
    },
    "Directory Hotlist (reorder by drag & drop)": {
        "zh_CN": "路径收藏夹 (通过拖拽重新排序)",
        "zh_TW": "常用路徑清單 (可拖曳重新排序)",
        "ja": "ディレクトリホットリスト (ドラッグ＆ドロップで並べ替え)",
        "ko": "디렉터리 단축 목록 (드래그 앤 드롭으로 순서 변경)",
        "de": "Verzeichnis-Hotlist (Umsortieren per Drag & Drop)",
        "fr": "Répertoires favoris (réorganiser par glisser-déposer)",
        "ru": "Список каталогов (перетаскивание для сортировки)",
        "es": "Directorios favoritos (reordenar arrastrando y soltando)"
    },
    "Show Directory Hotlist": {
        "zh_CN": "显示路径收藏夹",
        "zh_TW": "顯示常用路徑清單",
        "ja": "ディレクトリホットリストを表示",
        "ko": "디렉터리 단축 목록 표시",
        "de": "Verzeichnis-Hotlist anzeigen",
        "fr": "Afficher les répertoires favoris",
        "ru": "Показать список каталогов",
        "es": "Mostrar directorios favoritos"
    },
    "Fully expand hotlist tree on open": {
        "zh_CN": "打开时展开全部收藏夹目录树",
        "zh_TW": "開啟時展開全部常用路徑樹狀結構",
        "ja": "開いたときにホットリストツリーを完全に展開",
        "ko": "열 때 단축 목록 트리를 완전히 펼치기",
        "de": "Hotlist-Struktur beim Öffnen vollständig ausklappen",
        "fr": "Déplier entièrement l'arborescence des favoris à l'ouverture",
        "ru": "Полностью разворачивать дерево списка при открытии",
        "es": "Expandir completamente el árbol de favoritos al abrir"
    },

    # Confirmations & Safety
    "Confirm close all tabs": {
        "zh_CN": "关闭所有标签页前确认",
        "zh_TW": "關閉所有標籤頁前確認",
        "ja": "すべてのタブを閉じる前に確認",
        "ko": "모든 탭을 닫기 전에 확인",
        "de": "Schließen aller Tabs bestätigen",
        "fr": "Confirmer la fermeture de tous les onglets",
        "ru": "Подтверждать закрытие всех вкладок",
        "es": "Confirmar el cierre de todas las pestañas"
    },
    "Confirm close locked tabs": {
        "zh_CN": "关闭已锁定标签页前确认",
        "zh_TW": "關閉已鎖定標籤頁前確認",
        "ja": "ロックされたタブを閉じる前に確認",
        "ko": "잠긴 탭을 닫기 전에 확인",
        "de": "Schließen gesperrter Tabs bestätigen",
        "fr": "Confirmer la fermeture des onglets verrouillés",
        "ru": "Подтверждать закрытие заблокированных вкладок",
        "es": "Confirmar el cierre de pestañas bloqueadas"
    },
    "Confirm delete operations": {
        "zh_CN": "删除操作前确认",
        "zh_TW": "刪除操作前確認",
        "ja": "削除操作の確認",
        "ko": "삭제 작업 시 확인",
        "de": "Löschvorgänge bestätigen",
        "fr": "Confirmer les opérations de suppression",
        "ru": "Подтверждать удаление",
        "es": "Confirmar operaciones de eliminación"
    },
    "Confirm file overwrite conflicts": {
        "zh_CN": "文件覆盖冲突时确认",
        "zh_TW": "檔案覆寫衝突時確認",
        "ja": "ファイル上書き競合の確認",
        "ko": "파일 덮어쓰기 충돌 시 확인",
        "de": "Überschreiben von Dateien bestätigen",
        "fr": "Confirmer les conflits d'écrasement de fichiers",
        "ru": "Подтверждать перезапись файлов",
        "es": "Confirmar conflictos de sobrescritura de archivos"
    },
    "Confirm Reset": {
        "zh_CN": "确认重置",
        "zh_TW": "確認重設",
        "ja": "リセットの確認",
        "ko": "초기화 확인",
        "de": "Zurücksetzen bestätigen",
        "fr": "Confirmer la réinitialisation",
        "ru": "Подтвердить сброс",
        "es": "Confirmar restablecimiento"
    },

    # Flat View Mode
    "Flat View (Branch View)": {
        "zh_CN": "平铺视图 (展开所有子目录)",
        "zh_TW": "平鋪檢視 (展開所有子資料夾)",
        "ja": "フラット表示 (すべての階層)",
        "ko": "플랫 보기 (모든 하위 폴더 펼치기)",
        "de": "Zweigansicht (alle Unterordner)",
        "fr": "Vue à plat (arborescence dépliée)",
        "ru": "Плоский вид (развернуть подпапки)",
        "es": "Vista plana (expandir subcarpetas)"
    },

    # AI Assistant Settings
    "AI Provider": {
        "zh_CN": "AI 服务提供商",
        "zh_TW": "AI 服務提供者",
        "ja": "AI プロバイダー",
        "ko": "AI 제공자",
        "de": "KI-Anbieter",
        "fr": "Fournisseur d'IA",
        "ru": "Поставщик ИИ",
        "es": "Proveedor de IA"
    },
    "AI request (seconds):": {
        "zh_CN": "AI 请求超时 (秒):",
        "zh_TW": "AI 請求逾時 (秒):",
        "ja": "AI リクエストのタイムアウト (秒):",
        "ko": "AI 요청 시간 제한 (초):",
        "de": "KI-Anforderungs-Timeout (Sekunden):",
        "fr": "Délai d'attente de la requête IA (secondes) :",
        "ru": "Тайм-аут запроса к ИИ (секунды):",
        "es": "Tiempo de espera de solicitud de IA (segundos):"
    },
    "API key, base URL, and model are required for testing.": {
        "zh_CN": "测试需要 API 密钥、基础 URL 和模型。",
        "zh_TW": "測試需要 API 金鑰、基底 URL 與模型。",
        "ja": "テストには API キー、ベース URL、モデルが必要です。",
        "ko": "테스트를 진행하려면 API 키, 기본 URL 및 모델이 필요합니다.",
        "de": "API-Schlüssel, Basis-URL und Modell sind für den Test erforderlich.",
        "fr": "La clé API, l'URL de base et le modèle sont requis pour le test.",
        "ru": "Для тестирования требуются ключ API, базовый URL и модель.",
        "es": "Se requieren clave API, URL base y modelo para la prueba."
    },

    # Tools, Benchmark & Associations
    "Disk Benchmark": {
        "zh_CN": "磁盘性能基准测试",
        "zh_TW": "磁碟效能評測",
        "ja": "ディスクベンチマーク",
        "ko": "디스크 벤치마크",
        "de": "Festplatten-Benchmark",
        "fr": "Test de performance du disque",
        "ru": "Тест скорости диска",
        "es": "Rendimiento del disco"
    },
    "System Benchmark": {
        "zh_CN": "系统基准测试",
        "zh_TW": "系統基準評測",
        "ja": "システムベンチマーク",
        "ko": "시스템 벤치마크",
        "de": "System-Benchmark",
        "fr": "Test de performance système",
        "ru": "Тест производительности системы",
        "es": "Rendimiento del sistema"
    },
    "Open Terminal Window": {
        "zh_CN": "打开终端窗口",
        "zh_TW": "開啟終端機視窗",
        "ja": "ターミナルウィンドウを開く",
        "ko": "터미널 창 열기",
        "de": "Terminalfenster öffnen",
        "fr": "Ouvrir la fenêtre du terminal",
        "ru": "Открыть окно терминала",
        "es": "Abrir ventana de terminal"
    },
    "Are you sure you want to restore factory default file associations?": {
        "zh_CN": "确定要恢复出厂默认文件关联吗？",
        "zh_TW": "確定要還原原廠預設檔案關聯嗎？",
        "ja": "ファイルの関連付けを出荷時設定に戻してもよろしいですか？",
        "ko": "파일 연결을 기본값으로 복원하시겠습니까?",
        "de": "Möchten Sie die standardmäßigen Dateiverknüpfungen wirklich wiederherstellen?",
        "fr": "Voulez-vous vraiment restaurer les associations de fichiers par défaut ?",
        "ru": "Вы уверены, что хотите восстановить ассоциации файлов по умолчанию?",
        "es": "¿Está seguro de que desea restaurar las asociaciones de archivos predeterminadas?"
    },
    "Are you sure you want to delete the selected associations?": {
        "zh_CN": "确定要删除选中的文件关联吗？",
        "zh_TW": "確定要刪除選取的檔案關聯嗎？",
        "ja": "選択したファイルの関連付けを削除してもよろしいですか？",
        "ko": "선택한 파일 연결을 삭제하시겠습니까?",
        "de": "Möchten Sie die ausgewählten Dateiverknüpfungen wirklich löschen?",
        "fr": "Voulez-vous vraiment supprimer les associations sélectionnées ?",
        "ru": "Вы уверены, что хотите удалить выбранные ассоциации?",
        "es": "¿Está seguro de que desea eliminar las asociaciones seleccionadas?"
    },

    # Logging Setup
    "Logging Setup": {
        "zh_CN": "日志设置",
        "zh_TW": "日誌設定",
        "ja": "ログ設定",
        "ko": "로그 설정",
        "de": "Protokolleinstellungen",
        "fr": "Configuration du journal",
        "ru": "Настройка ведения журнала",
        "es": "Configuración del registro"
    },
    "Create a log file:": {
        "zh_CN": "创建日志文件：",
        "zh_TW": "建立日誌檔案：",
        "ja": "ログファイルを作成:",
        "ko": "로그 파일 생성:",
        "de": "Protokolldatei erstellen:",
        "fr": "Créer un fichier journal :",
        "ru": "Создавать файл журнала:",
        "es": "Crear un archivo de registro:"
    },
    "Log errors": {
        "zh_CN": "记录错误",
        "zh_TW": "記錄錯誤",
        "ja": "エラーを記録",
        "ko": "오류 기록",
        "de": "Fehler protokollieren",
        "fr": "Enregistrer les erreurs",
        "ru": "Записывать ошибки",
        "es": "Registrar errores"
    },
    "Log successful operations": {
        "zh_CN": "记录成功操作",
        "zh_TW": "記錄成功的操作",
        "ja": "成功した操作を記録",
        "ko": "성공한 작업 기록",
        "de": "Erfolgreiche Operationen protokollieren",
        "fr": "Enregistrer les opérations réussies",
        "ru": "Записывать успешные операции",
        "es": "Registrar operaciones exitosas"
    },
    "Enable size-based log rotation": {
        "zh_CN": "启用基于大小的日志轮替",
        "zh_TW": "啟用依大小的日誌循環輪替",
        "ja": "サイズに基づくログローテーションを有効にする",
        "ko": "크기 기반 로그 순환 사용",
        "de": "Größenbasierte Protokollrotation aktivieren",
        "fr": "Activer la rotation des journaux basée sur la taille",
        "ru": "Включить ротацию журнала по размеру",
        "es": "Habilitar rotación de registros basada en tamaño"
    },
    "Include date in log filename": {
        "zh_CN": "在日志文件名中包含日期",
        "zh_TW": "在日誌檔名中包含日期",
        "ja": "ログファイル名に日付を含める",
        "ko": "로그 파일 이름에 날짜 포함",
        "de": "Datum im Protokolldateinamen einfügen",
        "fr": "Inclure la date dans le nom du fichier journal",
        "ru": "Включать дату в имя файла журнала",
        "es": "Incluir fecha en el nombre del archivo de registro"
    },

    # macOS Finder / Color Tags
    "Color Tags (macOS)": {
        "zh_CN": "颜色标签 (macOS)",
        "zh_TW": "顏色標籤 (macOS)",
        "ja": "カラータグ (macOS)",
        "ko": "색상 태그 (macOS)",
        "de": "Farbetiketten (macOS)",
        "fr": "Étiquettes de couleur (macOS)",
        "ru": "Цветные метки (macOS)",
        "es": "Etiquetas de color (macOS)"
    },
    "Show macOS Finder color tags in file panel": {
        "zh_CN": "在文件面板中显示 macOS Finder 颜色标签",
        "zh_TW": "在檔案面板中顯示 macOS Finder 顏色標籤",
        "ja": "ファイルパネルに macOS Finder のカラータグを表示",
        "ko": "파일 패널에 macOS Finder 색상 태그 표시",
        "de": "macOS Finder-Farbetiketten im Dateipanel anzeigen",
        "fr": "Afficher les étiquettes de couleur Finder macOS dans le panneau de fichiers",
        "ru": "Отображать цветные метки macOS Finder в панели файлов",
        "es": "Mostrar etiquetas de color de macOS Finder en el panel de archivos"
    },

    # Tutorial & Onboarding
    "Click the drive selector button above the panel, or press %s (⌥F1 for Left, ⌥F2 for Right) to quickly switch between mounted disks, network shares, and root paths.": {
        "zh_CN": "点击面板上方的磁盘选择按钮，或按 %s（左侧 ⌥F1，右侧 ⌥F2）快速切换已挂载磁盘、网络共享及根路径。",
        "zh_TW": "點擊面板上方的磁碟選取按鈕，或按 %s（左側 ⌥F1，右側 ⌥F2）快速切換已掛載磁碟、網路共享及根路徑。",
        "ja": "パネル上部のドライブ選択ボタンをクリックするか、%s (左: ⌥F1、右: ⌥F2) を押して、マウントされたディスク、ネットワーク共有、ルートパスをすばやく切り替えます。",
        "ko": "패널 상단의 드라이브 선택 버튼을 클릭하거나 %s(왼쪽 ⌥F1, 오른쪽 ⌥F2)을 눌러 마운트된 디스크, 네트워크 공유 및 루트 경로 간을 빠르게 전환합니다.",
        "de": "Laufwerksauswahl über dem Panel anklicken oder %s drücken (⌥F1 für links, ⌥F2 für rechts), um schnell zwischen Volumes, Freigaben und Stammverzeichnissen zu wechseln.",
        "fr": "Cliquez sur le sélecteur de lecteur au-dessus du panneau ou appuyez sur %s (⌥F1 pour gauche, ⌥F2 pour droite) pour basculer rapidement entre disques, partages réseau et chemins racines.",
        "ru": "Нажмите кнопку выбора диска над панелью или нажмите %s (⌥F1 для левой, ⌥F2 для правой), чтобы быстро переключаться между дисками, сетевыми ресурсами и корневыми путями.",
        "es": "Haga clic en el selector de unidad situado sobre el panel o pulse %s (⌥F1 para la izquierda, ⌥F2 para la derecha) para cambiar rápidamente entre discos, recursos de red y rutas raíz."
    },
    "ATBCmder displays two file panels side-by-side: Source (active) and Target (inactive). Most file operations naturally transfer items between them.": {
        "zh_CN": "ATBCmder 采用经典的双面板设计：源面板（活动）与目标面板（非活动）。绝大多数文件操作均可在两侧面板之间直接流转。",
        "zh_TW": "ATBCmder 採用經典的雙面板設計：來源面板（作用中）與目標面板（非作用中）。絕大多數檔案操作皆可在兩側面板之間直接流轉。",
        "ja": "ATBCmder は 2 つのファイルパネルを並べて表示します: ソース (アクティブ) とターゲット (非アクティブ)。多くのファイル操作は両者の間で自然に行われます。",
        "ko": "ATBCmder는 두 개의 파일 패널을 나란히 표시합니다: 원본(활성) 및 대상(비활성). 대부분의 파일 작업은 두 패널 간에 직관적으로 이루어집니다.",
        "de": "ATBCmder zeigt zwei Dateipanels nebeneinander: Quelle (aktiv) und Ziel (inaktiv). Die meisten Dateioperationen übertragen Elemente intuitiv dazwischen.",
        "fr": "ATBCmder affiche deux panneaux de fichiers côte à côte : Source (actif) et Cible (inactif). La plupart des opérations transfèrent les éléments de l'un à l'autre.",
        "ru": "ATBCmder отображает две файловые панели рядом: исходная (активная) и целевая (неактивная). Большинство операций перемещают файлы между ними.",
        "es": "ATBCmder muestra dos paneles de archivos contiguos: origen (activo) y destino (inactivo). La mayoría de operaciones transfieren elementos entre ambos."
    }
}

def clean_spaced_chinese(text: str) -> str:
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', text)
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', cleaned)
    return cleaned

def main():
    print(f"Applying Module 5 polished translations across {len(tier1)} languages...")
    
    # 1. Update PO files
    for lang in tier1:
        po_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.po"
        po = polib.pofile(str(po_path))
        count = 0
        
        # Pass 1: Apply explicitly curated translations
        for msgid, trans_map in M5_POLISHED.items():
            if lang in trans_map:
                target_str = trans_map[lang]
                valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
                if not valid:
                    print(f"ERROR: Placeholder mismatch for [{lang}] {msgid} -> {target_str}")
                    sys.exit(1)
                e = po.find(msgid)
                if e:
                    if e.msgstr != safe_str:
                        e.msgstr = safe_str
                        count += 1
                else:
                    new_e = polib.POEntry(msgid=msgid, msgstr=safe_str)
                    po.append(new_e)
                    count += 1
                    
        # Pass 2: Clean up broken spaced Chinese in zh_CN and zh_TW
        if lang in ("zh_CN", "zh_TW"):
            for e in po:
                if e.msgstr and re.search(r'[\u4e00-\u9fa5]\s+[\u4e00-\u9fa5]', e.msgstr):
                    if not re.search(r'[A-Za-z0-9()&]', e.msgstr):
                        cleaned = clean_spaced_chinese(e.msgstr)
                        if cleaned != e.msgstr:
                            e.msgstr = cleaned
                            count += 1

        po.save(str(po_path))
        print(f"[{lang}] Updated {count} entries in {po_path.name}")
        
        # Compile MO
        mo_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.mo"
        compile_po_to_mo(po_path, mo_path)
        print(f"[{lang}] Compiled {mo_path.name}")

    # 2. Update CURATED_TRANSLATIONS in glossary_data.py
    for msgid, translations in M5_POLISHED.items():
        for lang, target_str in translations.items():
            valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
            if valid and lang in CURATED_TRANSLATIONS:
                CURATED_TRANSLATIONS[lang][msgid] = safe_str

    glossary_path = REPO_ROOT / "scripts/glossary_data.py"
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write('"""\nCurated terminology and polished native translations for ATBCmder.\n"""\nfrom __future__ import annotations\n\n')
        f.write(f"CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {repr(CURATED_TRANSLATIONS)}\n")
    print("Successfully updated scripts/glossary_data.py with Module 5 terms.")

if __name__ == "__main__":
    main()
