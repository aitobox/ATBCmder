"""All shipped languages translate refined controls with safe placeholders."""
import gettext
from string import Formatter
from atbcmder.core.i18n import change_language, tr, set_language
from atbcmder.core.retranslate import retranslate_all
from atbcmder.ui.main_window import MainWindow
from atbcmder.ui.tooltip_registry import get_tooltip_data
from tests._paths import REPO_ROOT

MESSAGES = ("More", "{free} free of {total}", "{used} used", "{free} available", "Capacity unavailable", "License")


def test_theme_messages_present_in_every_catalog():
    root = REPO_ROOT / "src/atbcmder/locale"
    for path in root.glob("*/LC_MESSAGES/atbcmder.mo"):
        with path.open("rb") as stream:
            catalog = gettext.GNUTranslations(stream)
        for source in MESSAGES:
            value = catalog.gettext(source)
            assert value != source, (path.parent.parent.name, source)
            fields = lambda s: {name for _, name, _, _ in Formatter().parse(s) if name is not None}
            assert fields(value) == fields(source)


def test_live_retranslation_updates_accessibility_and_capacity(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    # Wide enough that no toolbar button collapses into the overflow menu.
    window.resize(3200, 900)
    window.show()
    meter = window.left_panel.storage_meter
    meter.set_usage(0, 0)
    try:
        for language in ("en", "zh_CN", "zh_TW", "ar"):
            change_language(language)
            retranslate_all()
            action = next(a for a in window.main_toolbar.actions() if a.property("command_id") == "cm_Copy")
            button = window.main_toolbar.widgetForAction(action)
            assert button.accessibleName() == get_tooltip_data("cm_Copy").title
            assert meter.text() == tr("Capacity unavailable")
            assert window.left_panel.drive_combo.accessibleDescription() == meter.description()
            if language == "zh_CN":
                assert meter.text() == "无法获取容量"
                assert any(a.text() == "许可证" for a in window.main_toolbar.actions())
    finally:
        set_language("en")
