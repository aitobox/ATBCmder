#!/usr/bin/env python3
"""
Generate and apply Module 2 translations:
Command registry, cm_* definitions, dummy_i18n.py, and page_hotkeys.py.
"""
import sys
import re
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import polib
from scripts.compile_mo import compile_po_to_mo
from scripts.sync_all_translations import validate_and_fix_placeholders
from scripts.glossary_data import CURATED_TRANSLATIONS

tier1 = ["zh_CN", "zh_TW", "ja", "ko", "de", "fr", "ru", "es"]

# Curated high-precision dictionary for Module 2 commands & hotkeys
M2_POLISHED = {
    # Directory & Navigation Commands
    "Change to parent": {
        "zh_CN": "进入上级目录",
        "zh_TW": "進入上層目錄",
        "ja": "親フォルダーへ移動",
        "ko": "상위 디렉터리로 이동",
        "de": "In übergeordnetes Verzeichnis wechseln",
        "fr": "Aller au dossier parent",
        "ru": "Перейти в родительский каталог",
        "es": "Ir a la carpeta superior"
    },
    "Change to home directory": {
        "zh_CN": "进入主目录",
        "zh_TW": "進入個人專屬目錄",
        "ja": "ホームフォルダーへ移動",
        "ko": "홈 디렉터리로 이동",
        "de": "In Home-Verzeichnis wechseln",
        "fr": "Aller au dossier personnel",
        "ru": "Перейти в домашний каталог",
        "es": "Ir al directorio personal"
    },
    "Change to root": {
        "zh_CN": "进入根目录",
        "zh_TW": "進入根目錄",
        "ja": "ルートフォルダーへ移動",
        "ko": "루트 디렉터리로 이동",
        "de": "In Stammverzeichnis wechseln",
        "fr": "Aller à la racine",
        "ru": "Перейти в корневой каталог",
        "es": "Ir a la raíz"
    },
    "Change directory": {
        "zh_CN": "更改目录",
        "zh_TW": "變更目錄",
        "ja": "ディレクトリを変更",
        "ko": "디렉터리 변경",
        "de": "Verzeichnis wechseln",
        "fr": "Changer de dossier",
        "ru": "Сменить каталог",
        "es": "Cambiar de directorio"
    },
    "ChangePanelRoot": {
        "zh_CN": "进入面板根目录",
        "zh_TW": "進入面板根目錄",
        "ja": "パネルのルートへ移動",
        "ko": "패널 루트로 이동",
        "de": "Stammverzeichnis des Panels öffnen",
        "fr": "Aller à la racine du panneau",
        "ru": "Перейти в корень панели",
        "es": "Ir a la raíz del panel"
    },
    "SetHomeDir": {
        "zh_CN": "设为主目录",
        "zh_TW": "設為個人專屬目錄",
        "ja": "ホームフォルダーに設定",
        "ko": "홈 디렉터리로 설정",
        "de": "Als Home-Verzeichnis festlegen",
        "fr": "Définir comme dossier personnel",
        "ru": "Установить домашний каталог",
        "es": "Establecer directorio de inicio"
    },
    "SetNewDir": {
        "zh_CN": "设置新目录",
        "zh_TW": "設定新目錄",
        "ja": "新しいディレクトリを設定",
        "ko": "새 디렉터리 설정",
        "de": "Neues Verzeichnis festlegen",
        "fr": "Définir un nouveau dossier",
        "ru": "Установить новый каталог",
        "es": "Establecer nuevo directorio"
    },
    "SetPath": {
        "zh_CN": "设置路径",
        "zh_TW": "設定路徑",
        "ja": "パスを設定",
        "ko": "경로 설정",
        "de": "Pfad festlegen",
        "fr": "Définir le chemin",
        "ru": "Установить путь",
        "es": "Establecer ruta"
    },
    "SetPathFromHistory": {
        "zh_CN": "从历史记录设置路径",
        "zh_TW": "從歷程記錄設定路徑",
        "ja": "履歴からパスを設定",
        "ko": "방문 기록에서 경로 설정",
        "de": "Pfad aus Verlauf festlegen",
        "fr": "Définir le chemin depuis l'historique",
        "ru": "Установить путь из истории",
        "es": "Establecer ruta desde historial"
    },
    "SetPathFromPanel": {
        "zh_CN": "从对侧面板设置路径",
        "zh_TW": "從對側面板設定路徑",
        "ja": "対向パネルからパスを設定",
        "ko": "반대쪽 패널에서 경로 설정",
        "de": "Pfad aus gegenüberliegendem Panel festlegen",
        "fr": "Définir le chemin depuis l'autre panneau",
        "ru": "Установить путь из соседней панели",
        "es": "Establecer ruta desde panel opuesto"
    },
    "Open path from history": {
        "zh_CN": "从历史记录打开路径",
        "zh_TW": "從歷程記錄開啟路徑",
        "ja": "履歴からパスを開く",
        "ko": "방문 기록에서 경로 열기",
        "de": "Pfad aus Verlauf öffnen",
        "fr": "Ouvrir le chemin depuis l'historique",
        "ru": "Открыть путь из истории",
        "es": "Abrir ruta desde historial"
    },
    "Show directory history": {
        "zh_CN": "显示目录历史记录",
        "zh_TW": "顯示目錄歷程記錄",
        "ja": "ディレクトリ履歴を表示",
        "ko": "디렉터리 방문 기록 표시",
        "de": "Verzeichnisverlauf anzeigen",
        "fr": "Afficher l'historique des dossiers",
        "ru": "Показать историю каталогов",
        "es": "Mostrar historial de carpetas"
    },
    "History next": {
        "zh_CN": "历史下一项",
        "zh_TW": "歷程下一項",
        "ja": "履歴: 次へ",
        "ko": "방문 기록: 다음",
        "de": "Verlauf: Vorwärts",
        "fr": "Historique suivant",
        "ru": "История: вперёд",
        "es": "Historial: adelante"
    },
    "History prev": {
        "zh_CN": "历史上一项",
        "zh_TW": "歷程上一項",
        "ja": "履歴: 戻る",
        "ko": "방문 기록: 이전",
        "de": "Verlauf: Zurück",
        "fr": "Historique précédent",
        "ru": "История: назад",
        "es": "Historial: atrás"
    },
    "Go to next drive": {
        "zh_CN": "切换到下一个驱动器",
        "zh_TW": "切換至下一個磁碟機",
        "ja": "次のドライブへ移動",
        "ko": "다음 드라이브로 이동",
        "de": "Zum nächsten Laufwerk wechseln",
        "fr": "Aller au lecteur suivant",
        "ru": "Перейти к следующему диску",
        "es": "Ir a la siguiente unidad"
    },
    "Go to previous drive": {
        "zh_CN": "切换到上一个驱动器",
        "zh_TW": "切換至上一個磁碟機",
        "ja": "前のドライブへ移動",
        "ko": "이전 드라이브로 이동",
        "de": "Zum vorherigen Laufwerk wechseln",
        "fr": "Aller au lecteur précédent",
        "ru": "Перейти к предыдущему диску",
        "es": "Ir a la unidad anterior"
    },
    "Toggle drive buttons": {
        "zh_CN": "显示/隐藏驱动器按钮",
        "zh_TW": "顯示/隱藏磁碟機按鈕",
        "ja": "ドライブボタンの表示/非表示",
        "ko": "드라이브 버튼 표시/숨기기",
        "de": "Laufwerkstasten ein-/ausblenden",
        "fr": "Afficher/Masquer les boutons de lecteur",
        "ru": "Показать/скрыть кнопки дисков",
        "es": "Mostrar/Ocultar botones de unidad"
    },

    # Directory Hotlist (Bookmark) Commands
    "Add Current Directory to Hotlist": {
        "zh_CN": "添加当前目录到路径收藏夹",
        "zh_TW": "新增目前目錄至常用目錄",
        "ja": "現在のフォルダーをブックマークに追加",
        "ko": "현재 디렉터리를 자주 찾는 디렉터리에 추가",
        "de": "Aktuelles Verzeichnis zur Verzeichnisliste hinzufügen",
        "fr": "Ajouter le dossier actuel aux favoris",
        "ru": "Добавить текущий каталог в избранное",
        "es": "Agregar carpeta actual a favoritos"
    },
    "Add current dir to hotlist": {
        "zh_CN": "添加当前目录到路径收藏夹",
        "zh_TW": "新增目前目錄至常用目錄",
        "ja": "現在のフォルダーをブックマークに追加",
        "ko": "현재 디렉터리를 자주 찾는 디렉터리에 추가",
        "de": "Aktuelles Verzeichnis zur Verzeichnisliste hinzufügen",
        "fr": "Ajouter le dossier actuel aux favoris",
        "ru": "Добавить текущий каталог в избранное",
        "es": "Agregar carpeta actual a favoritos"
    },
    "Add to Directory Hotlist": {
        "zh_CN": "添加到路径收藏夹",
        "zh_TW": "新增至常用目錄",
        "ja": "ブックマークに追加",
        "ko": "자주 찾는 디렉터리에 추가",
        "de": "Zur Verzeichnisliste hinzufügen",
        "fr": "Ajouter aux dossiers favoris",
        "ru": "Добавить в избранные каталоги",
        "es": "Agregar a carpetas favoritas"
    },
    "DirectoryHotlistAdd": {
        "zh_CN": "添加到路径收藏夹",
        "zh_TW": "新增至常用目錄",
        "ja": "ブックマークに追加",
        "ko": "자주 찾는 디렉터리에 추가",
        "de": "Zur Verzeichnisliste hinzufügen",
        "fr": "Ajouter aux dossiers favoris",
        "ru": "Добавить в избранные каталоги",
        "es": "Agregar a carpetas favoritas"
    },
    "DirectoryHotlistConfigure": {
        "zh_CN": "配置路径收藏夹",
        "zh_TW": "設定常用目錄",
        "ja": "ブックマークの設定",
        "ko": "자주 찾는 디렉터리 설정",
        "de": "Verzeichnisliste konfigurieren",
        "fr": "Configurer les dossiers favoris",
        "ru": "Настройка списка каталогов",
        "es": "Configurar carpetas favoritas"
    },
    "DirectoryHotlistExpandAll": {
        "zh_CN": "全部展开路径收藏夹",
        "zh_TW": "全部展開常用目錄",
        "ja": "ブックマークをすべて展開",
        "ko": "자주 찾는 디렉터리 모두 펼치기",
        "de": "Verzeichnisliste vollständig aufklappen",
        "fr": "Développer tous les dossiers favoris",
        "ru": "Развернуть все избранные каталоги",
        "es": "Expandir todas las carpetas favoritas"
    },
    "DirectoryHotlistInsert": {
        "zh_CN": "插入到路径收藏夹",
        "zh_TW": "插入至常用目錄",
        "ja": "ブックマークに挿入",
        "ko": "자주 찾는 디렉터리에 삽입",
        "de": "In Verzeichnisliste einfügen",
        "fr": "Insérer dans les dossiers favoris",
        "ru": "Вставить в избранные каталоги",
        "es": "Insertar en carpetas favoritas"
    },
    "DirectoryHotlistRefresh": {
        "zh_CN": "刷新路径收藏夹",
        "zh_TW": "重新整理常用目錄",
        "ja": "ブックマークを更新",
        "ko": "자주 찾는 디렉터리 새로 고침",
        "de": "Verzeichnisliste aktualisieren",
        "fr": "Actualiser les dossiers favoris",
        "ru": "Обновить избранные каталоги",
        "es": "Actualizar carpetas favoritas"
    },
    "DirectoryHotlistSortBy": {
        "zh_CN": "排序路径收藏夹",
        "zh_TW": "排序常用目錄",
        "ja": "ブックマークをソート",
        "ko": "자주 찾는 디렉터리 정렬",
        "de": "Verzeichnisliste sortieren",
        "fr": "Trier les dossiers favoris",
        "ru": "Сортировать избранные каталоги",
        "es": "Ordenar carpetas favoritas"
    },
    "Directory hotlist configuration": {
        "zh_CN": "路径收藏夹配置",
        "zh_TW": "常用目錄設定",
        "ja": "ブックマークの設定",
        "ko": "자주 찾는 디렉터리 설정",
        "de": "Konfiguration der Verzeichnisliste",
        "fr": "Configuration des dossiers favoris",
        "ru": "Настройка списка избранных каталогов",
        "es": "Configuración de carpetas favoritas"
    },
    "Expand All in Directory Hotlist": {
        "zh_CN": "展开路径收藏夹中的所有内容",
        "zh_TW": "展開常用目錄中的所有項目",
        "ja": "ブックマークの全フォルダーを展開",
        "ko": "자주 찾는 디렉터리 항목 모두 펼치기",
        "de": "Alle Einträge der Verzeichnisliste aufklappen",
        "fr": "Développer tous les dossiers favoris",
        "ru": "Развернуть все элементы в списке избранных каталогов",
        "es": "Expandir todo en carpetas favoritas"
    },
    "Insert into Directory Hotlist": {
        "zh_CN": "插入到路径收藏夹",
        "zh_TW": "插入至常用目錄",
        "ja": "ブックマークに挿入",
        "ko": "자주 찾는 디렉터리에 삽입",
        "de": "In Verzeichnisliste einfügen",
        "fr": "Insérer dans les dossiers favoris",
        "ru": "Вставить в избранные каталоги",
        "es": "Insertar en carpetas favoritas"
    },
    "Refresh Directory Hotlist": {
        "zh_CN": "刷新路径收藏夹",
        "zh_TW": "重新整理常用目錄",
        "ja": "ブックマークを更新",
        "ko": "자주 찾는 디렉터리 새로 고침",
        "de": "Verzeichnisliste aktualisieren",
        "fr": "Actualiser les dossiers favoris",
        "ru": "Обновить список избранных каталогов",
        "es": "Actualizar carpetas favoritas"
    },
    "Remove Irrelevant Hotlist Entries": {
        "zh_CN": "移除无效的路径收藏项",
        "zh_TW": "移除無效的常用目錄項目",
        "ja": "無効なブックマーク項目を削除",
        "ko": "유효하지 않은 자주 찾는 디렉터리 항목 제거",
        "de": "Ungültige Einträge aus Verzeichnisliste entfernen",
        "fr": "Supprimer les entrées favorites obsolètes",
        "ru": "Удалить несуществующие избранные каталоги",
        "es": "Eliminar elementos no válidos de favoritos"
    },

    # File Operations & Commands
    "AllFileOperations": {
        "zh_CN": "全部文件操作",
        "zh_TW": "所有檔案操作",
        "ja": "すべてのファイル操作",
        "ko": "모든 파일 작업",
        "de": "Alle Dateioperationen",
        "fr": "Toutes les opérations de fichiers",
        "ru": "Все файловые операции",
        "es": "Todas las operaciones de archivos"
    },
    "ApplyFileAttr": {
        "zh_CN": "应用文件属性",
        "zh_TW": "套用檔案屬性",
        "ja": "ファイル属性を適用",
        "ko": "파일 속성 적용",
        "de": "Dateiattribute anwenden",
        "fr": "Appliquer les attributs de fichier",
        "ru": "Применить атрибуты файла",
        "es": "Aplicar atributos de archivo"
    },
    "ChangeFileAttr": {
        "zh_CN": "修改文件属性",
        "zh_TW": "變更檔案屬性",
        "ja": "ファイル属性を変更",
        "ko": "파일 속성 변경",
        "de": "Dateiattribute ändern",
        "fr": "Modifier les attributs de fichier",
        "ru": "Изменить атрибуты файла",
        "es": "Modificar atributos de archivo"
    },
    "Apply shell command to file": {
        "zh_CN": "对文件执行 Shell 命令",
        "zh_TW": "對檔案執行 Shell 指令",
        "ja": "ファイルに対してシェルコマンドを実行",
        "ko": "파일에 셸 명령 실행",
        "de": "Shell-Befehl auf Datei anwenden",
        "fr": "Exécuter la commande shell sur le fichier",
        "ru": "Применить команду оболочки к файлу",
        "es": "Ejecutar comando de shell en archivo"
    },
    "Calculate Space": {
        "zh_CN": "计算占用空间",
        "zh_TW": "計算佔用空間",
        "ja": "使用容量を計算",
        "ko": "폴더 점유 공간 계산",
        "de": "Belegten Speicherplatz berechnen",
        "fr": "Calculer l'espace occupé",
        "ru": "Подсчитать занимаемое место",
        "es": "Calcular espacio ocupado"
    },
    "Calculate checksum": {
        "zh_CN": "计算校验和",
        "zh_TW": "計算總和檢查碼",
        "ja": "チェックサムを計算",
        "ko": "체크섬 계산",
        "de": "Prüfsumme berechnen",
        "fr": "Calculer la somme de contrôle",
        "ru": "Вычислить контрольную сумму",
        "es": "Calcular suma de control"
    },
    "Calculate File Checksums": {
        "zh_CN": "计算文件校验和",
        "zh_TW": "計算檔案總和檢查碼",
        "ja": "ファイルのチェックサムを計算",
        "ko": "파일 체크섬 계산",
        "de": "Dateiprüfsummen berechnen",
        "fr": "Calculer les sommes de contrôle des fichiers",
        "ru": "Вычислить контрольные суммы файлов",
        "es": "Calcular sumas de control de archivos"
    },
    "Verify checksum": {
        "zh_CN": "验证校验和",
        "zh_TW": "驗證總和檢查碼",
        "ja": "チェックサムを検証",
        "ko": "체크섬 검증",
        "de": "Prüfsumme überprüfen",
        "fr": "Vérifier la somme de contrôle",
        "ru": "Проверить контрольную сумму",
        "es": "Verificar suma de control"
    },
    "Compare directories": {
        "zh_CN": "比较目录",
        "zh_TW": "比對目錄",
        "ja": "ディレクトリを比較",
        "ko": "디렉터리 비교",
        "de": "Verzeichnisse vergleichen",
        "fr": "Comparer les dossiers",
        "ru": "Сравнить каталоги",
        "es": "Comparar carpetas"
    },
    "Compare files": {
        "zh_CN": "比较文件",
        "zh_TW": "比對檔案",
        "ja": "ファイルを比較",
        "ko": "파일 비교",
        "de": "Dateien vergleichen",
        "fr": "Comparer les fichiers",
        "ru": "Сравнить файлы",
        "es": "Comparar archivos"
    },
    "Compare by content": {
        "zh_CN": "按内容对比",
        "zh_TW": "依內容比對",
        "ja": "内容で比較",
        "ko": "내용 비교",
        "de": "Nach Inhalt vergleichen",
        "fr": "Comparer par contenu",
        "ru": "Сравнить по содержимому",
        "es": "Comparar por contenido"
    },
    "CompareFileEntries": {
        "zh_CN": "对比文件条目",
        "zh_TW": "比對檔案項目",
        "ja": "ファイルエントリーを比較",
        "ko": "파일 항목 비교",
        "de": "Dateieinträge vergleichen",
        "fr": "Comparer les entrées de fichiers",
        "ru": "Сравнить элементы файлов",
        "es": "Comparar entradas de archivo"
    },
    "CompareFiles": {
        "zh_CN": "比较文件",
        "zh_TW": "比對檔案",
        "ja": "ファイルを比較",
        "ko": "파일 비교",
        "de": "Dateien vergleichen",
        "fr": "Comparer les fichiers",
        "ru": "Сравнить файлы",
        "es": "Comparar archivos"
    },
    "Copy selected files": {
        "zh_CN": "复制所选文件",
        "zh_TW": "複製所選檔案",
        "ja": "選択したファイルをコピー",
        "ko": "선택한 파일 복사",
        "de": "Ausgewählte Dateien kopieren",
        "fr": "Copier les fichiers sélectionnés",
        "ru": "Копировать выбранные файлы",
        "es": "Copiar archivos seleccionados"
    },
    "Copy without confirmation": {
        "zh_CN": "直接复制 (无需确认)",
        "zh_TW": "直接複製 (無須確認)",
        "ja": "確認なしでコピー",
        "ko": "확인 없이 복사",
        "de": "Ohne Bestätigung kopieren",
        "fr": "Copier sans confirmation",
        "ru": "Копировать без подтверждения",
        "es": "Copiar sin confirmación"
    },
    "Move selected files": {
        "zh_CN": "移动所选文件",
        "zh_TW": "移動所選檔案",
        "ja": "選択したファイルを移動",
        "ko": "선택한 파일 이동",
        "de": "Ausgewählte Dateien verschieben",
        "fr": "Déplacer les fichiers sélectionnés",
        "ru": "Переместить выбранные файлы",
        "es": "Mover archivos seleccionados"
    },
    "Move without confirmation": {
        "zh_CN": "直接移动 (无需确认)",
        "zh_TW": "直接移動 (無須確認)",
        "ja": "確認なしで移動",
        "ko": "확인 없이 이동",
        "de": "Ohne Bestätigung verschieben",
        "fr": "Déplacer sans confirmation",
        "ru": "Переместить без подтверждения",
        "es": "Mover sin confirmación"
    },
    "Delete selected files": {
        "zh_CN": "删除所选文件",
        "zh_TW": "刪除所選檔案",
        "ja": "選択したファイルを削除",
        "ko": "선택한 파일 삭제",
        "de": "Ausgewählte Dateien löschen",
        "fr": "Supprimer les fichiers sélectionnés",
        "ru": "Удалить выбранные файлы",
        "es": "Eliminar archivos seleccionados"
    },
    "Securely delete (wipe)": {
        "zh_CN": "安全擦除 (彻底粉碎)",
        "zh_TW": "安全抹除 (徹底粉碎)",
        "ja": "完全消去 (復元不能)",
        "ko": "영구 완전 삭제 (와이프)",
        "de": "Sicher löschen (Schreddern)",
        "fr": "Effacer en toute sécurité (broyer)",
        "ru": "Безвозвратное удаление (затирание)",
        "es": "Eliminar de forma segura (triturar)"
    },
    "CopyByPanel 1": {
        "zh_CN": "复制到左侧面板",
        "zh_TW": "複製至左側面板",
        "ja": "左パネルへコピー",
        "ko": "왼쪽 패널로 복사",
        "de": "In linkes Panel kopieren",
        "fr": "Copier vers le panneau gauche",
        "ru": "Копировать в левую панель",
        "es": "Copiar al panel izquierdo"
    },
    "CopyByPanel 2": {
        "zh_CN": "复制到右侧面板",
        "zh_TW": "複製至右側面板",
        "ja": "右パネルへコピー",
        "ko": "오른쪽 패널로 복사",
        "de": "In rechtes Panel kopieren",
        "fr": "Copier vers le panneau droit",
        "ru": "Копировать в правую панель",
        "es": "Copiar al panel derecho"
    },
    "CopyRightPanel": {
        "zh_CN": "复制到右侧面板",
        "zh_TW": "複製至右側面板",
        "ja": "右パネルへコピー",
        "ko": "오른쪽 패널로 복사",
        "de": "In rechtes Panel kopieren",
        "fr": "Copier vers le panneau droit",
        "ru": "Копировать в правую панель",
        "es": "Copiar al panel derecho"
    },
    "CopyDetails": {
        "zh_CN": "复制文件详细信息",
        "zh_TW": "複製檔案詳細資訊",
        "ja": "ファイル詳細情報をコピー",
        "ko": "파일 세부 정보 복사",
        "de": "Dateidetails kopieren",
        "fr": "Copier les détails du fichier",
        "ru": "Копировать сведения о файлах",
        "es": "Copiar detalles del archivo"
    },
    "CopyDialog": {
        "zh_CN": "打开复制对话框",
        "zh_TW": "開啟複製對話方塊",
        "ja": "コピーダイアログを表示",
        "ko": "복사 대화상자 표시",
        "de": "Kopierdialog anzeigen",
        "fr": "Afficher la boîte de dialogue de copie",
        "ru": "Показать диалог копирования",
        "es": "Mostrar diálogo de copia"
    },
    "CopyNames": {
        "zh_CN": "复制文件名",
        "zh_TW": "複製檔案名稱",
        "ja": "ファイル名をコピー",
        "ko": "파일 이름 복사",
        "de": "Dateinamen kopieren",
        "fr": "Copier les noms de fichiers",
        "ru": "Копировать имена файлов",
        "es": "Copiar nombres de archivo"
    },
    "CopyProgressCancel": {
        "zh_CN": "取消复制进度",
        "zh_TW": "取消複製進度",
        "ja": "コピー進捗をキャンセル",
        "ko": "복사 진행 취소",
        "de": "Kopiervorgang abbrechen",
        "fr": "Annuler la copie en cours",
        "ru": "Отменить ход копирования",
        "es": "Cancelar progreso de copia"
    },
    "CopyToClipboard": {
        "zh_CN": "复制到剪贴板",
        "zh_TW": "複製至剪貼簿",
        "ja": "クリップボードにコピー",
        "ko": "클립보드에 복사",
        "de": "In die Zwischenablage kopieren",
        "fr": "Copier dans le presse-papiers",
        "ru": "Копировать в буфер обмена",
        "es": "Copiar al portapapeles"
    },
    "CutToClipboard": {
        "zh_CN": "剪切到剪贴板",
        "zh_TW": "剪下至剪貼簿",
        "ja": "クリップボードに切り取り",
        "ko": "클립보드로 잘라내기",
        "de": "In die Zwischenablage ausschneiden",
        "fr": "Couper dans le presse-papiers",
        "ru": "Вырезать в буфер обмена",
        "es": "Cortar al portapapeles"
    },
    "Copy filename to clipboard": {
        "zh_CN": "复制文件名到剪贴板",
        "zh_TW": "複製檔案名稱至剪貼簿",
        "ja": "ファイル名をクリップボードにコピー",
        "ko": "파일 이름을 클립보드에 복사",
        "de": "Dateinamen in die Zwischenablage kopieren",
        "fr": "Copier le nom du fichier dans le presse-papiers",
        "ru": "Копировать имя файла в буфер обмена",
        "es": "Copiar nombre de archivo al portapapeles"
    },
    "Copy full file path to clipboard": {
        "zh_CN": "复制文件完整路径到剪贴板",
        "zh_TW": "複製檔案完整路徑至剪貼簿",
        "ja": "ファイルのフルパスをクリップボードにコピー",
        "ko": "전체 파일 경로를 클립보드에 복사",
        "de": "Vollständigen Dateipfad in die Zwischenablage kopieren",
        "fr": "Copier le chemin complet du fichier dans le presse-papiers",
        "ru": "Копировать полный путь к файлу в буфер обмена",
        "es": "Copiar ruta completa del archivo al portapapeles"
    },
    "Copy full names to clipboard": {
        "zh_CN": "复制完整名称到剪贴板",
        "zh_TW": "複製完整名稱至剪貼簿",
        "ja": "完全修飾名をクリップボードにコピー",
        "ko": "전체 이름을 클립보드에 복사",
        "de": "Vollständige Namen in die Zwischenablage kopieren",
        "fr": "Copier les noms complets dans le presse-papiers",
        "ru": "Копировать полные имена в буфер обмена",
        "es": "Copiar nombres completos al portapapeles"
    },
    "Copy full path to clipboard": {
        "zh_CN": "复制完整路径到剪贴板",
        "zh_TW": "複製完整路徑至剪貼簿",
        "ja": "フルパスをクリップボードにコピー",
        "ko": "전체 경로를 클립보드에 복사",
        "de": "Vollständigen Pfad in die Zwischenablage kopieren",
        "fr": "Copier le chemin complet dans le presse-papiers",
        "ru": "Копировать полный путь в буфер обмена",
        "es": "Copiar ruta completa al portapapeles"
    },
    "Copy names to clipboard": {
        "zh_CN": "复制名称到剪贴板",
        "zh_TW": "複製名稱至剪貼簿",
        "ja": "名前をクリップボードにコピー",
        "ko": "이름을 클립보드에 복사",
        "de": "Namen in die Zwischenablage kopieren",
        "fr": "Copier les noms dans le presse-papiers",
        "ru": "Копировать имена в буфер обмена",
        "es": "Copiar nombres al portapapeles"
    },
    "Add path to command line": {
        "zh_CN": "添加路径到命令行",
        "zh_TW": "新增路徑至指令列",
        "ja": "コマンドラインにパスを追加",
        "ko": "명령줄에 경로 추가",
        "de": "Pfad zur Befehlszeile hinzufügen",
        "fr": "Ajouter le chemin à la ligne de commande",
        "ru": "Добавить путь в командную строку",
        "es": "Agregar ruta a la línea de comandos"
    },
    "Add Filename To Command Line": {
        "zh_CN": "添加文件名到命令行",
        "zh_TW": "新增檔案名稱至指令列",
        "ja": "コマンドラインにファイル名を追加",
        "ko": "명령줄에 파일 이름 추가",
        "de": "Dateinamen zur Befehlszeile hinzufügen",
        "fr": "Ajouter le nom de fichier à la ligne de commande",
        "ru": "Добавить имя файла в командную строку",
        "es": "Agregar nombre de archivo a la línea de comandos"
    },
    "Add Path And Filename To Command Line": {
        "zh_CN": "添加完整路径与文件名到命令行",
        "zh_TW": "新增完整路徑與檔案名稱至指令列",
        "ja": "コマンドラインにフルパスとファイル名を追加",
        "ko": "명령줄에 전체 경로 및 파일 이름 추가",
        "de": "Pfad und Dateinamen zur Befehlszeile hinzufügen",
        "fr": "Ajouter le chemin et le nom de fichier à la ligne de commande",
        "ru": "Добавить путь и имя файла в командную строку",
        "es": "Agregar ruta y nombre de archivo a la línea de comandos"
    },
    "Create hard link": {
        "zh_CN": "创建硬链接",
        "zh_TW": "建立永久連結",
        "ja": "ハードリンクを作成",
        "ko": "하드 링크 생성",
        "de": "Hardlink erstellen",
        "fr": "Créer un lien matériel",
        "ru": "Создать жёсткую ссылку",
        "es": "Crear enlace duro"
    },
    "Create symbolic link": {
        "zh_CN": "创建符号链接",
        "zh_TW": "建立符號連結",
        "ja": "シンボリックリンクを作成",
        "ko": "심볼릭 링크 생성",
        "de": "Symbolischen Link erstellen",
        "fr": "Créer un lien symbolique",
        "ru": "Создать символическую ссылку",
        "es": "Crear enlace simbólico"
    },
    "Create file link": {
        "zh_CN": "创建文件链接",
        "zh_TW": "建立檔案連結",
        "ja": "ファイルリンクを作成",
        "ko": "파일 링크 생성",
        "de": "Dateiverknüpfung erstellen",
        "fr": "Créer un lien de fichier",
        "ru": "Создать ссылку на файл",
        "es": "Crear enlace de archivo"
    },

    # Selection & Mark Commands
    "Mark all files": {
        "zh_CN": "选中所有文件",
        "zh_TW": "選取所有檔案",
        "ja": "すべてのファイルを選択",
        "ko": "모든 파일 선택",
        "de": "Alle Dateien markieren",
        "fr": "Sélectionner tous les fichiers",
        "ru": "Выделить все файлы",
        "es": "Seleccionar todos los archivos"
    },
    "Unmark all files": {
        "zh_CN": "取消选中所有文件",
        "zh_TW": "取消選取所有檔案",
        "ja": "すべてのファイルの選択を解除",
        "ko": "모든 파일 선택 해제",
        "de": "Markierung aller Dateien aufheben",
        "fr": "Désélectionner tous les fichiers",
        "ru": "Снять выделение со всех файлов",
        "es": "Deseleccionar todos los archivos"
    },
    "Mark group": {
        "zh_CN": "选择匹配组",
        "zh_TW": "選取比對組",
        "ja": "グループを選択",
        "ko": "그룹 선택",
        "de": "Gruppe markieren",
        "fr": "Sélectionner un groupe",
        "ru": "Выделить группу",
        "es": "Seleccionar grupo"
    },
    "Unmark group": {
        "zh_CN": "取消选择匹配组",
        "zh_TW": "取消選取比對組",
        "ja": "グループの選択を解除",
        "ko": "그룹 선택 해제",
        "de": "Gruppenmarkierung aufheben",
        "fr": "Désélectionner un groupe",
        "ru": "Снять выделение с группы",
        "es": "Deseleccionar grupo"
    },
    "Mark group by pattern": {
        "zh_CN": "按通配符模式选择组",
        "zh_TW": "依萬用字元式選取組",
        "ja": "パターンでグループを選択",
        "ko": "패턴으로 그룹 선택",
        "de": "Gruppe nach Muster markieren",
        "fr": "Sélectionner un groupe par motif",
        "ru": "Выделить группу по шаблону",
        "es": "Seleccionar grupo por patrón"
    },
    "Unmark group by pattern": {
        "zh_CN": "按通配符模式取消选择组",
        "zh_TW": "依萬用字元式取消選取組",
        "ja": "パターンでグループの選択を解除",
        "ko": "패턴으로 그룹 선택 해제",
        "de": "Gruppenmarkierung nach Muster aufheben",
        "fr": "Désélectionner un groupe par motif",
        "ru": "Снять выделение с группы по шаблону",
        "es": "Deseleccionar grupo por patrón"
    },
    "MarkEverything": {
        "zh_CN": "选中全部项目",
        "zh_TW": "選取全部項目",
        "ja": "すべての項目を選択",
        "ko": "모든 항목 선택",
        "de": "Alles markieren",
        "fr": "Tout sélectionner",
        "ru": "Выделить всё",
        "es": "Seleccionar todo"
    },
    "UnmarkEverything": {
        "zh_CN": "取消选中全部项目",
        "zh_TW": "取消選取全部項目",
        "ja": "すべての項目の選択を解除",
        "ko": "모든 항목 선택 해제",
        "de": "Alle Markierungen aufheben",
        "fr": "Tout désélectionner",
        "ru": "Снять всё выделение",
        "es": "Deseleccionar todo"
    },
    "MarkUnMarkAll": {
        "zh_CN": "全选 / 反选切换",
        "zh_TW": "全選 / 反向選取切換",
        "ja": "全選択 / 全解除の切り替え",
        "ko": "전체 선택 / 전체 해제 전환",
        "de": "Alle auswählen / abwählen umschalten",
        "fr": "Basculer tout sélectionner / désélectionner",
        "ru": "Инвертировать выделение всего",
        "es": "Alternar seleccionar / deseleccionar todo"
    },
    "Clear all marks": {
        "zh_CN": "清除所有选中标记",
        "zh_TW": "清除所有選取標記",
        "ja": "すべての選択マークをクリア",
        "ko": "모든 선택 표시 지우기",
        "de": "Alle Markierungen löschen",
        "fr": "Effacer toutes les sélections",
        "ru": "Снять все отметки",
        "es": "Borrar todas las selecciones"
    },
    "Select or deselect file": {
        "zh_CN": "选择或取消选择文件",
        "zh_TW": "選取或取消選取檔案",
        "ja": "ファイルの選択 / 解除",
        "ko": "파일 선택 또는 선택 해제",
        "de": "Datei auswählen oder abwählen",
        "fr": "Sélectionner ou désélectionner le fichier",
        "ru": "Выделить или снять выделение с файла",
        "es": "Seleccionar o deseleccionar archivo"
    },
    "RestoreSelection": {
        "zh_CN": "恢复上一次选择",
        "zh_TW": "還原上一次選取",
        "ja": "前回の選択範囲を復元",
        "ko": "이전 선택 복원",
        "de": "Vorherige Auswahl wiederherstellen",
        "fr": "Restaurer la sélection précédente",
        "ru": "Восстановить предыдущее выделение",
        "es": "Restaurar selección anterior"
    },
    "SaveSelection": {
        "zh_CN": "保存当前选择",
        "zh_TW": "儲存目前選取",
        "ja": "選択範囲を保存",
        "ko": "현재 선택 저장",
        "de": "Aktuelle Auswahl speichern",
        "fr": "Enregistrer la sélection actuelle",
        "ru": "Сохранить текущее выделение",
        "es": "Guardar selección actual"
    },
    "SaveSelectionToFile": {
        "zh_CN": "保存选中列表至文件",
        "zh_TW": "儲存選取清單至檔案",
        "ja": "選択リストをファイルに保存",
        "ko": "선택 목록을 파일로 저장",
        "de": "Auswahlliste in Datei speichern",
        "fr": "Enregistrer la sélection dans un fichier",
        "ru": "Сохранить список выделения в файл",
        "es": "Guardar selección en un archivo"
    },
    "LoadSelectionFromFile": {
        "zh_CN": "从文件加载选择列表",
        "zh_TW": "從檔案載入選取清單",
        "ja": "ファイルから選択リストを読み込む",
        "ko": "파일에서 선택 목록 불러오기",
        "de": "Auswahlliste aus Datei laden",
        "fr": "Charger la sélection depuis un fichier",
        "ru": "Загрузить список выделения из файла",
        "es": "Cargar selección desde un archivo"
    },

    # Tab Management Commands
    "Close tab": {
        "zh_CN": "关闭标签页",
        "zh_TW": "關閉分頁",
        "ja": "タブを閉じる",
        "ko": "탭 닫기",
        "de": "Tab schließen",
        "fr": "Fermer l'onglet",
        "ru": "Закрыть вкладку",
        "es": "Cerrar pestaña"
    },
    "Close all tabs": {
        "zh_CN": "关闭所有标签页",
        "zh_TW": "關閉所有分頁",
        "ja": "すべてのタブを閉じる",
        "ko": "모든 탭 닫기",
        "de": "Alle Tabs schließen",
        "fr": "Fermer tous les onglets",
        "ru": "Закрыть все вкладки",
        "es": "Cerrar todas las pestañas"
    },
    "Close other tabs": {
        "zh_CN": "关闭其他标签页",
        "zh_TW": "關閉其他分頁",
        "ja": "他のタブを閉じる",
        "ko": "다른 탭 닫기",
        "de": "Andere Tabs schließen",
        "fr": "Fermer les autres onglets",
        "ru": "Закрыть остальные вкладки",
        "es": "Cerrar las demás pestañas"
    },
    "Copy tab to other panel": {
        "zh_CN": "复制标签页到对侧面板",
        "zh_TW": "複製分頁至對側面板",
        "ja": "対向パネルにタブをコピー",
        "ko": "반대쪽 패널로 탭 복사",
        "de": "Tab in gegenüberliegendes Panel kopieren",
        "fr": "Copier l'onglet vers l'autre panneau",
        "ru": "Копировать вкладку на соседнюю панель",
        "es": "Copiar pestaña al panel opuesto"
    },
    "Move tab to other panel": {
        "zh_CN": "移动标签页到对侧面板",
        "zh_TW": "移動分頁至對側面板",
        "ja": "対向パネルにタブを移動",
        "ko": "반대쪽 패널로 탭 이동",
        "de": "Tab in gegenüberliegendes Panel verschieben",
        "fr": "Déplacer l'onglet vers l'autre panneau",
        "ru": "Переместить вкладку на соседнюю панель",
        "es": "Mover pestaña al panel opuesto"
    },
    "Move tab to left": {
        "zh_CN": "将标签页左移",
        "zh_TW": "將分頁向左移",
        "ja": "タブを左へ移動",
        "ko": "탭을 왼쪽으로 이동",
        "de": "Tab nach links verschieben",
        "fr": "Déplacer l'onglet vers la gauche",
        "ru": "Переместить вкладку влево",
        "es": "Mover pestaña a la izquierda"
    },
    "Move tab to right": {
        "zh_CN": "将标签页右移",
        "zh_TW": "將分頁向右移",
        "ja": "タブを右へ移動",
        "ko": "탭을 오른쪽으로 이동",
        "de": "Tab nach rechts verschieben",
        "fr": "Déplacer l'onglet vers la droite",
        "ru": "Переместить вкладку вправо",
        "es": "Mover pestaña a la derecha"
    },
    "Save tab": {
        "zh_CN": "保存标签页",
        "zh_TW": "儲存分頁",
        "ja": "タブを保存",
        "ko": "탭 저장",
        "de": "Tab speichern",
        "fr": "Enregistrer l'onglet",
        "ru": "Сохранить вкладку",
        "es": "Guardar pestaña"
    },
    "SaveTabs": {
        "zh_CN": "保存标签页列表",
        "zh_TW": "儲存分頁清單",
        "ja": "タブ構成を保存",
        "ko": "탭 목록 저장",
        "de": "Tabs speichern",
        "fr": "Enregistrer les onglets",
        "ru": "Сохранить вкладки",
        "es": "Guardar pestañas"
    },
    "LoadTabs": {
        "zh_CN": "加载标签页列表",
        "zh_TW": "載入分頁清單",
        "ja": "タブ構成を読み込む",
        "ko": "탭 목록 불러오기",
        "de": "Tabs laden",
        "fr": "Charger les onglets",
        "ru": "Загрузить вкладки",
        "es": "Cargar pestañas"
    },
    "RestoreTabs": {
        "zh_CN": "恢复上次标签页",
        "zh_TW": "還原上次分頁",
        "ja": "前回のタブを復元",
        "ko": "이전 탭 복원",
        "de": "Tabs wiederherstellen",
        "fr": "Restaurer les onglets",
        "ru": "Восстановить вкладки",
        "es": "Restaurar pestañas"
    },
    "TabsList": {
        "zh_CN": "标签页列表",
        "zh_TW": "分頁清單",
        "ja": "タブ一覧",
        "ko": "탭 목록",
        "de": "Tab-Liste",
        "fr": "Liste des onglets",
        "ru": "Список вкладок",
        "es": "Lista de pestañas"
    },
    "TabsPopup": {
        "zh_CN": "弹出标签页菜单",
        "zh_TW": "彈出分頁選單",
        "ja": "タブポップアップメニュー",
        "ko": "탭 팝업 메뉴",
        "de": "Tab-Popupmenü",
        "fr": "Menu contextuel des onglets",
        "ru": "Всплывающее меню вкладок",
        "es": "Menú emergente de pestañas"
    },

    # Index Activation Tabs 1-9
    "Activate Tab By Index 1": {
        "zh_CN": "切换到标签页 1", "zh_TW": "切換至分頁 1", "ja": "タブ 1 に切り替え", "ko": "탭 1로 전환",
        "de": "Zu Tab 1 wechseln", "fr": "Activer l'onglet 1", "ru": "Перейти на вкладку 1", "es": "Activar pestaña 1"
    },
    "Activate Tab By Index 2": {
        "zh_CN": "切换到标签页 2", "zh_TW": "切換至分頁 2", "ja": "タブ 2 に切り替え", "ko": "탭 2로 전환",
        "de": "Zu Tab 2 wechseln", "fr": "Activer l'onglet 2", "ru": "Перейти на вкладку 2", "es": "Activar pestaña 2"
    },
    "Activate Tab By Index 3": {
        "zh_CN": "切换到标签页 3", "zh_TW": "切換至分頁 3", "ja": "タブ 3 に切り替え", "ko": "탭 3로 전환",
        "de": "Zu Tab 3 wechseln", "fr": "Activer l'onglet 3", "ru": "Перейти на вкладку 3", "es": "Activar pestaña 3"
    },
    "Activate Tab By Index 4": {
        "zh_CN": "切换到标签页 4", "zh_TW": "切換至分頁 4", "ja": "タブ 4 に切り替え", "ko": "탭 4로 전환",
        "de": "Zu Tab 4 wechseln", "fr": "Activer l'onglet 4", "ru": "Перейти на вкладку 4", "es": "Activar pestaña 4"
    },
    "Activate Tab By Index 5": {
        "zh_CN": "切换到标签页 5", "zh_TW": "切換至分頁 5", "ja": "タブ 5 に切り替え", "ko": "탭 5로 전환",
        "de": "Zu Tab 5 wechseln", "fr": "Activer l'onglet 5", "ru": "Перейти на вкладку 5", "es": "Activar pestaña 5"
    },
    "Activate Tab By Index 6": {
        "zh_CN": "切换到标签页 6", "zh_TW": "切換至分頁 6", "ja": "タブ 6 に切り替え", "ko": "탭 6로 전환",
        "de": "Zu Tab 6 wechseln", "fr": "Activer l'onglet 6", "ru": "Перейти на вкладку 6", "es": "Activar pestaña 6"
    },
    "Activate Tab By Index 7": {
        "zh_CN": "切换到标签页 7", "zh_TW": "切換至分頁 7", "ja": "タブ 7 に切り替え", "ko": "탭 7로 전환",
        "de": "Zu Tab 7 wechseln", "fr": "Activer l'onglet 7", "ru": "Перейти на вкладку 7", "es": "Activar pestaña 7"
    },
    "Activate Tab By Index 8": {
        "zh_CN": "切换到标签页 8", "zh_TW": "切換至分頁 8", "ja": "タブ 8 に切り替え", "ko": "탭 8로 전환",
        "de": "Zu Tab 8 wechseln", "fr": "Activer l'onglet 8", "ru": "Перейти на вкладку 8", "es": "Activar pestaña 8"
    },
    "Activate Tab By Index 9": {
        "zh_CN": "切换到标签页 9", "zh_TW": "切換至分頁 9", "ja": "タブ 9 に切り替え", "ko": "탭 9로 전환",
        "de": "Zu Tab 9 wechseln", "fr": "Activer l'onglet 9", "ru": "Перейти на вкладку 9", "es": "Activar pestaña 9"
    },

    # System & Maintenance Commands
    "Check for updates": {
        "zh_CN": "检查更新",
        "zh_TW": "檢查更新",
        "ja": "アップデートを確認",
        "ko": "업데이트 확인",
        "de": "Nach Updates suchen",
        "fr": "Rechercher des mises à jour",
        "ru": "Проверить обновления",
        "es": "Buscar actualizaciones"
    },
    "Check for updates dialog": {
        "zh_CN": "检查更新对话框",
        "zh_TW": "檢查更新對話方塊",
        "ja": "アップデート確認ダイアログ",
        "ko": "업데이트 확인 대화상자",
        "de": "Dialog „Nach Updates suchen“",
        "fr": "Boîte de dialogue de mise à jour",
        "ru": "Диалог проверки обновлений",
        "es": "Diálogo de comprobación de actualizaciones"
    },
    "CheckForNewVersion": {
        "zh_CN": "检查新版本",
        "zh_TW": "檢查新版本",
        "ja": "新しいバージョンを確認",
        "ko": "새 버전 확인",
        "de": "Nach neuer Version suchen",
        "fr": "Vérifier les nouvelles versions",
        "ru": "Проверить наличие новой версии",
        "es": "Comprobar nueva versión"
    },
    "Exit application": {
        "zh_CN": "退出应用程序",
        "zh_TW": "結束應用程式",
        "ja": "アプリケーションを終了",
        "ko": "애플리케이션 종료",
        "de": "Anwendung beenden",
        "fr": "Quitter l'application",
        "ru": "Выйти из приложения",
        "es": "Salir de la aplicación"
    },
    "ExitGracefully": {
        "zh_CN": "安全退出程序",
        "zh_TW": "安全結束程式",
        "ja": "正常終了",
        "ko": "안전하게 종료",
        "de": "Sauber beenden",
        "fr": "Quitter proprement",
        "ru": "Корректный выход",
        "es": "Salir correctamente"
    },
    "Benchmark": {
        "zh_CN": "磁盘性能基准测试",
        "zh_TW": "磁碟效能基準測試",
        "ja": "ディスクベンチマーク",
        "ko": "디스크 벤치마크",
        "de": "Festplatten-Benchmark",
        "fr": "Test de performance disque (Benchmark)",
        "ru": "Тест производительности диска",
        "es": "Prueba de rendimiento de disco"
    },
    "Disk benchmark": {
        "zh_CN": "磁盘基准测试",
        "zh_TW": "磁碟基準測試",
        "ja": "ディスクベンチマーク",
        "ko": "디스크 벤치마크",
        "de": "Festplatten-Benchmark",
        "fr": "Test de performance disque",
        "ru": "Тест производительности диска",
        "es": "Prueba de rendimiento de disco"
    },
    "BackupRestore": {
        "zh_CN": "配置备份与恢复",
        "zh_TW": "設定備份與還原",
        "ja": "バックアップと復元",
        "ko": "백업 및 복원",
        "de": "Sichern und Wiederherstellen",
        "fr": "Sauvegarde et restauration",
        "ru": "Резервное копирование и восстановление",
        "es": "Copia de seguridad y restauración"
    },
    "Backup Files": {
        "zh_CN": "备份文件",
        "zh_TW": "備份檔案",
        "ja": "ファイルをバックアップ",
        "ko": "파일 백업",
        "de": "Dateien sichern",
        "fr": "Sauvegarder les fichiers",
        "ru": "Создать резервную копию файлов",
        "es": "Hacer copia de seguridad de archivos"
    },

    # View & UI Display Commands
    "Brief view": {
        "zh_CN": "精简列表视图",
        "zh_TW": "精簡清單檢視",
        "ja": "簡易リスト表示",
        "ko": "간단히 보기",
        "de": "Kompaktansicht",
        "fr": "Vue compacte",
        "ru": "Краткий список",
        "es": "Vista compacta"
    },
    "Brief View Mode": {
        "zh_CN": "精简视图模式",
        "zh_TW": "精簡檢視模式",
        "ja": "簡易表示モード",
        "ko": "간략히 보기 모드",
        "de": "Kompakter Anzeigemodus",
        "fr": "Mode d'affichage compact",
        "ru": "Режим краткого просмотра",
        "es": "Modo de vista compacta"
    },
    "Columns view": {
        "zh_CN": "详细列视图",
        "zh_TW": "詳細資料欄檢視",
        "ja": "詳細列表示",
        "ko": "세부 열 보기",
        "de": "Detailspaltenansicht",
        "fr": "Vue détaillée par colonnes",
        "ru": "Подробный вид (колонки)",
        "es": "Vista de columnas detallada"
    },
    "Horizontal File Panels": {
        "zh_CN": "水平排列双面板",
        "zh_TW": "水平排列雙面板",
        "ja": "上下分割パネル",
        "ko": "가로 분할 패널",
        "de": "Horizontale Dateifenster",
        "fr": "Panneaux de fichiers horizontaux",
        "ru": "Горизонтальное разделение панелей",
        "es": "Paneles de archivos horizontales"
    },
    "Show As Hexadecimal": {
        "zh_CN": "以十六进制模式显示",
        "zh_TW": "以十六進位模式顯示",
        "ja": "16進数モードで表示",
        "ko": "16진수 모드로 표시",
        "de": "Im Hexadezimalmodus anzeigen",
        "fr": "Afficher en mode hexadécimal",
        "ru": "Показать в шестнадцатеричном виде",
        "es": "Mostrar en modo hexadecimal"
    },
    "Show Context Menu": {
        "zh_CN": "显示右键上下文菜单",
        "zh_TW": "顯示右鍵快顯功能表",
        "ja": "コンテキストメニューを表示",
        "ko": "우클릭 컨텍스트 메뉴 표시",
        "de": "Kontextmenü anzeigen",
        "fr": "Afficher le menu contextuel",
        "ru": "Показать контекстное меню",
        "es": "Mostrar menú contextual"
    },
    "Wrap Text": {
        "zh_CN": "自动换行",
        "zh_TW": "自動換行",
        "ja": "テキストの自動折り返し",
        "ko": "자동 줄 바꿈",
        "de": "Automatischer Zeilenumbruch",
        "fr": "Retour automatique à la ligne",
        "ru": "Автоматический перенос строк",
        "es": "Ajuste de línea automático"
    },
    "Synchronize Directories": {
        "zh_CN": "同步目录",
        "zh_TW": "同步目錄",
        "ja": "ディレクトリの同期",
        "ko": "디렉터리 동기화",
        "de": "Verzeichnisse synchronisieren",
        "fr": "Synchroniser les dossiers",
        "ru": "Синхронизация каталогов",
        "es": "Sincronizar directorios"
    },
    "View as archive": {
        "zh_CN": "作为压缩包浏览",
        "zh_TW": "作為壓縮檔瀏覽",
        "ja": "アーカイブとして閲覧",
        "ko": "압축 파일로 열기",
        "de": "Als Archiv öffnen",
        "fr": "Ouvrir comme archive",
        "ru": "Открыть как архив",
        "es": "Abrir como archivo comprimido"
    },
    "ZoomIn": {
        "zh_CN": "放大",
        "zh_TW": "放大",
        "ja": "拡大",
        "ko": "확대",
        "de": "Vergrößern",
        "fr": "Zoom avant",
        "ru": "Увеличить",
        "es": "Acercar"
    },
    "ZoomOut": {
        "zh_CN": "缩小",
        "zh_TW": "縮小",
        "ja": "縮小",
        "ko": "축소",
        "de": "Verkleinern",
        "fr": "Zoom arrière",
        "ru": "Уменьшить",
        "es": "Alejar"
    },
    "ZoomReset": {
        "zh_CN": "重置缩放",
        "zh_TW": "重設縮放",
        "ja": "倍率をリセット",
        "ko": "확대/축소 원래대로",
        "de": "Zoom zurücksetzen",
        "fr": "Réinitialiser le zoom",
        "ru": "Сбросить масштаб",
        "es": "Restablecer zoom"
    },
    "Search for files": {
        "zh_CN": "搜索文件",
        "zh_TW": "搜尋檔案",
        "ja": "ファイルを検索",
        "ko": "파일 검색",
        "de": "Nach Dateien suchen",
        "fr": "Rechercher des fichiers",
        "ru": "Поиск файлов",
        "es": "Buscar archivos"
    },
    "Search in files": {
        "zh_CN": "在文件中搜索内容",
        "zh_TW": "在檔案中搜尋內容",
        "ja": "ファイル内の文字列を検索",
        "ko": "파일 내 텍스트 검색",
        "de": "In Dateiinhalten suchen",
        "fr": "Rechercher dans les fichiers",
        "ru": "Поиск внутри файлов",
        "es": "Buscar en el contenido de archivos"
    },
    "EditCopy": {
        "zh_CN": "复制",
        "zh_TW": "複製",
        "ja": "コピー",
        "ko": "복사",
        "de": "Kopieren",
        "fr": "Copier",
        "ru": "Копировать",
        "es": "Copiar"
    },
    "EditCut": {
        "zh_CN": "剪切",
        "zh_TW": "剪下",
        "ja": "切り取り",
        "ko": "잘라내기",
        "de": "Ausschneiden",
        "fr": "Couper",
        "ru": "Вырезать",
        "es": "Cortar"
    },
    "EditPaste": {
        "zh_CN": "粘贴",
        "zh_TW": "貼上",
        "ja": "貼り付け",
        "ko": "붙여넣기",
        "de": "Einfügen",
        "fr": "Coller",
        "ru": "Вставить",
        "es": "Pegar"
    },
    "EditUndo": {
        "zh_CN": "撤销",
        "zh_TW": "復原",
        "ja": "元に戻す",
        "ko": "실행 취소",
        "de": "Rückgängig",
        "fr": "Annuler",
        "ru": "Отменить",
        "es": "Deshacer"
    },
    "EditRedo": {
        "zh_CN": "重做",
        "zh_TW": "重做",
        "ja": "やり直し",
        "ko": "다시 실행",
        "de": "Wiederholen",
        "fr": "Rétablir",
        "ru": "Повторить",
        "es": "Rehacer"
    },
    "EditNew": {
        "zh_CN": "新建",
        "zh_TW": "新增",
        "ja": "新規作成",
        "ko": "새로 만들기",
        "de": "Neu",
        "fr": "Nouveau",
        "ru": "Создать",
        "es": "Nuevo"
    },
    "EditPlainText": {
        "zh_CN": "编辑纯文本",
        "zh_TW": "編輯純文字",
        "ja": "プレーンテキストを編集",
        "ko": "일반 텍스트 편집",
        "de": "Klartext bearbeiten",
        "fr": "Modifier en texte brut",
        "ru": "Редактировать простой текст",
        "es": "Editar texto sin formato"
    },
    "QuickFilter checkAll": {
        "zh_CN": "快速过滤全选",
        "zh_TW": "快速篩選全選",
        "ja": "クイックフィルターをすべて選択",
        "ko": "빠른 필터 모두 선택",
        "de": "Schnellfilter: Alle aktivieren",
        "fr": "Filtre rapide: tout cocher",
        "ru": "Быстрый фильтр: отметить все",
        "es": "Filtro rápido: marcar todo"
    },
    "QuickFilter uncheckAll": {
        "zh_CN": "快速过滤取消全选",
        "zh_TW": "快速篩選取消全選",
        "ja": "クイックフィルターの選択をすべて解除",
        "ko": "빠른 필터 모두 선택 해제",
        "de": "Schnellfilter: Alle abwählen",
        "fr": "Filtre rapide: tout décocher",
        "ru": "Быстрый фильтр: снять отметку со всех",
        "es": "Filtro rápido: desmarcar todo"
    },
    "QuickSearch checkAll": {
        "zh_CN": "快速搜索全选",
        "zh_TW": "快速搜尋全選",
        "ja": "クイック検索をすべて選択",
        "ko": "빠른 검색 모두 선택",
        "de": "Schnellsuche: Alle aktivieren",
        "fr": "Recherche rapide: tout cocher",
        "ru": "Быстрый поиск: отметить все",
        "es": "Búsqueda rápida: marcar todo"
    },
    "OptionsDirectory SortCheck": {
        "zh_CN": "目录排序与检查设置",
        "zh_TW": "目錄排序與檢查設定",
        "ja": "ディレクトリソート・検査設定",
        "ko": "디렉터리 정렬 및 검사 설정",
        "de": "Verzeichnissortierung und Prüfeinstellungen",
        "fr": "Paramètres de tri et vérification des dossiers",
        "ru": "Настройки сортировки и проверки каталогов",
        "es": "Configuración de ordenación y comprobación de carpetas"
    },
    "FileAssoc": {
        "zh_CN": "文件类型关联",
        "zh_TW": "檔案類型關聯",
        "ja": "ファイル関連付け",
        "ko": "파일 연결 프로그램",
        "de": "Dateizuordnungen",
        "fr": "Associations de fichiers",
        "ru": "Файловые ассоциации",
        "es": "Asociaciones de archivo"
    },
    "FindDupes": {
        "zh_CN": "查找重复文件",
        "zh_TW": "尋找重複檔案",
        "ja": "重複ファイルを検索",
        "ko": "중복 파일 찾기",
        "de": "Doppelte Dateien suchen",
        "fr": "Rechercher les doublons",
        "ru": "Поиск дубликатов файлов",
        "es": "Buscar archivos duplicados"
    },
    "ICoConfig": {
        "zh_CN": "图标显示配置",
        "zh_TW": "圖示顯示設定",
        "ja": "アイコン表示設定",
        "ko": "아이콘 설정",
        "de": "Symbolkonfiguration",
        "fr": "Configuration des icônes",
        "ru": "Настройка значков",
        "es": "Configuración de iconos"
    }
}

def clean_spaced_chinese(text: str) -> str:
    """Fix spaced out Chinese words e.g. '添加 路径 到 命令 行' -> '添加路径到命令行'"""
    # Replace space between two CJK characters
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', text)
    # Run twice to handle multiple adjacent spaces
    cleaned = re.sub(r'([\u4e00-\u9fa5])\s+([\u4e00-\u9fa5])', r'\1\2', cleaned)
    return cleaned

def main():
    print(f"Applying Module 2 polished commands across {len(tier1)} languages...")
    
    # 1. Update PO files
    for lang in tier1:
        po_path = REPO_ROOT / f"src/atbcmder/locale/{lang}/LC_MESSAGES/atbcmder.po"
        po = polib.pofile(str(po_path))
        count = 0
        
        # Pass 1: Apply explicitly curated translations
        for msgid, trans_map in M2_POLISHED.items():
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
                    # Don't alter strings that look like hotkey labels or numbers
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
    for msgid, translations in M2_POLISHED.items():
        for lang, target_str in translations.items():
            valid, safe_str = validate_and_fix_placeholders(msgid, target_str)
            if valid and lang in CURATED_TRANSLATIONS:
                CURATED_TRANSLATIONS[lang][msgid] = safe_str

    glossary_path = REPO_ROOT / "scripts/glossary_data.py"
    with open(glossary_path, "w", encoding="utf-8") as f:
        f.write('"""\nCurated terminology and polished native translations for ATBCmder.\n"""\nfrom __future__ import annotations\n\n')
        f.write(f"CURATED_TRANSLATIONS: dict[str, dict[str, str]] = {repr(CURATED_TRANSLATIONS)}\n")
    print("Successfully updated scripts/glossary_data.py with Module 2 terms.")

if __name__ == "__main__":
    main()
