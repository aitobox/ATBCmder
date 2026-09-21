"""Build Arabic locale (ar) for ATBCmder.
Generates atbcmder.po and compiles atbcmder.mo using msgfmt.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

LOCALE_DIR = Path(__file__).resolve().parent.parent / "src" / "atbcmder" / "locale" / "ar" / "LC_MESSAGES"
LOCALE_DIR.mkdir(parents=True, exist_ok=True)

PO_FILE = LOCALE_DIR / "atbcmder.po"
MO_FILE = LOCALE_DIR / "atbcmder.mo"

TRANSLATIONS: dict[str, str] = {
    # File Panel & Columns
    "Name": "الاسم",
    "Size": "الحجم",
    "Modified": "تاريخ التعديل",
    "Date": "التاريخ",
    "Attr": "السمات",
    "Attributes": "السمات",
    "Type": "النوع",
    "Ext": "الامتداد",
    "Extension": "الامتداد",
    "Path": "المسار",
    "Root": "الجذر",

    # Bottom Actions / Function Keys
    "View": "عرض",
    "Edit": "تعديل",
    "Copy": "نسخ",
    "Move": "نقل",
    "Delete": "حذف",
    "New Folder": "مجلد جديد",
    "Quit": "إنهاء",
    "F3 View": "F3 عرض",
    "F4 Edit": "F4 تعديل",
    "F5 Copy": "F5 نسخ",
    "F6 Move": "F6 نقل",
    "F7 NewFolder": "F7 مجلد جديد",
    "F8 Delete": "F8 حذف",

    # Navigation & Views
    "Brief": "موجز",
    "Columns": "أعمدة",
    "Thumbnails": "مصغرات",
    "Flat view": "عرض مسطح",
    "Quick view": "معاينة سريعة",
    "Horizontal split": "تقسيم أفقي",
    "Vertical split": "تقسيم عمودي",
    "Switch Panel": "تبديل اللوحة",
    "New Tab": "علامة تبويب جديدة",
    "Close Tab": "إغلاق التبويب",
    "Close tab": "إغلاق التبويب",
    "Duplicate Tab": "مضاعفة التبويب",

    # Status & Telemetry
    "CPU": "المعالج",
    "RAM": "الذاكرة",
    "Net": "الشبكة",
    "Network": "الشبكة",
    "Disk": "القرص",
    "Free": "متاح",
    "Total": "الإجمالي",
    "Used": "مستخدم",
    "Selected": "المحدد",
    "Selected %s of %s": "تم تحديد %s من %s",
    "%d files, %d folders": "%d ملفات، %d مجلدات",
    "%d differences": "%d اختلافات",
    "0 bytes": "0 بايت",
    "bytes": "بايت",

    # Universal Viewer
    "Universal Viewer": "العارض الشامل",
    "File": "ملف",
    "Encoding": "الترميز",
    "Search": "بحث",
    "Line": "سطر",
    "Lines": "أسطر",
    "Wrap": "التفاف",
    "Mode": "الوضع",

    # Diff Viewer
    "Diff Viewer": "مقارن الفروق",
    "Compare": "مقارنة",
    "Differences": "الاختلافات",
    "Next": "التالي",
    "Previous": "السابق",
    "Synchronized": "متزامن",

    # Multi-Rename Tool
    "Multi-Rename Tool": "أداة إعادة التسمية المتعددة",
    "Multi-Rename": "إعادة تسمية متعددة",
    "Mask": "القالب",
    "File name": "اسم الملف",
    "Find": "بحث",
    "Replace": "استبدال",
    "Counter": "العداد",
    "RegEx": "تعبير نمطي",
    "Start": "بدء",
    "Step": "خطوة",
    "Digits": "أرقام",
    "Reset": "إعادة تعيين",
    "Apply": "تطبيق",
    "Cancel": "إلغاء",
    "Close": "إغلاق",

    # Sync Dirs
    "Synchronize Directories": "مزامنة المجلدات",
    "Synchronize": "مزامنة",
    "Asymmetric": "غير متماثل",
    "Subdirectories": "المجلدات الفرعية",
    "by content": "حسب المحتوى",
    "ignore date": "تجاهل التاريخ",
    "Left": "يسار",
    "Right": "يمين",
    "Direction": "الاتجاه",
    "Copy to right": "نسخ إلى اليمين",
    "Copy to left": "نسخ إلى اليسار",
    "Equal": "متطابق",
    "Not equal": "مختلف",
    "Unknown": "غير معروف",

    # Disk Space Treemap Analyzer
    "Disk Space Analyzer": "محلل مساحة القرص",
    "Disk Usage": "استهلاك القرص",
    "Treemap": "خريطة شجرية",
    "Scan": "فحص",
    "Stop": "إيقاف",
    "Refresh": "تحديث",
    "Folder Size": "حجم المجلد",
    "Items": "عناصر",
}

# Header
header = """msgid ""
msgstr ""
"Project-Id-Version: atbcmder 1.0\\n"
"Report-Msgid-Bugs-To: \\n"
"PO-Revision-Date: \\n"
"Last-Translator: ATBCmder Team\\n"
"Language-Team: Arabic <ar@li.org>\\n"
"Language: ar\\n"
"MIME-Version: 1.0\\n"
"Content-Type: text/plain; charset=UTF-8\\n"
"Content-Transfer-Encoding: 8bit\\n"
"Plural-Forms: nplurals=6; plural=(n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : n%100>=11 && n%100<=99 ? 4 : 5);\\n"

"""

lines = [header]
for msgid, msgstr in TRANSLATIONS.items():
    # Escape quotes
    safe_id = msgid.replace('"', '\\"')
    safe_str = msgstr.replace('"', '\\"')
    lines.append(f'msgid "{safe_id}"\nmsgstr "{safe_str}"\n\n')

PO_FILE.write_text("".join(lines), encoding="utf-8")
print(f"Written Arabic PO file: {PO_FILE} ({len(TRANSLATIONS)} entries)")

# Compile using msgfmt
cmd = ["/opt/homebrew/anaconda3/bin/msgfmt", "-o", str(MO_FILE), str(PO_FILE)]
subprocess.run(cmd, check=True)
print(f"Compiled Arabic MO file: {MO_FILE} ({MO_FILE.stat().st_size} bytes)")
