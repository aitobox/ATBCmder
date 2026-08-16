from atbcmder.core import i18n
from atbcmder.core.i18n import tr

def test_tray_translations_zh_CN():
    try:
        i18n.change_language("zh_CN")
        assert tr("Minimize to system tray (Requires Restart)") == "最小化到托盘 (需要重启生效)"
        assert tr("Show Main Window") == "打开主界面"
        assert tr("Hide Main Window") == "隐藏主界面"
        assert tr("Exit") == "退出"
    finally:
        i18n.change_language("en")
