"""Tests for tutorial internationalization (i18n) and catalog coverage in zh_CN."""

import pytest
from atbcmder.core.i18n import current_language, safe_tr, set_language, tr
from atbcmder.ui.tutorial import (
    TutorialCard,
    TutorialWelcomeDialog,
    get_chapters,
    get_tutorial_steps,
)
from tests._platform import pretend_platform


@pytest.fixture(autouse=True)
def _restore_language():
    """Ensure language is reset to English after each test."""
    orig = current_language()
    yield
    set_language(orig if orig else "en")


def test_tutorial_translations_basic():
    """Verify that key tutorial strings translate properly in zh_CN."""
    set_language("zh_CN")
    assert current_language() == "zh_CN"

    # Menu action & core labels
    assert tr("Interactive &Tutorial...") == "交互式教程(&T)..."

    # Chapter titles
    assert tr("Dual-Panel Basics") == "双面板基础"
    assert tr("File Operations") == "文件操作"
    assert tr("Tab Management") == "标签页管理"
    assert tr("Path Navigation") == "路径导航"
    assert tr("View Modes & Layout") == "视图模式与布局"
    assert tr("File Inspection") == "文件查看与编辑"
    assert tr("System Tools & Maintenance") == "系统工具与维护"
    assert tr("Advanced Features & Help") == "高级功能与帮助"
    assert tr("Completion & Next Steps") == "教程完成与下一步"


def test_tutorial_steps_chinese_generation(monkeypatch: pytest.MonkeyPatch):
    """Verify that get_chapters() and get_tutorial_steps() return translated texts under zh_CN."""
    monkeypatch.setattr("sys.platform", "darwin")  # the full 32-step macOS curriculum
    pretend_platform(monkeypatch, "darwin")
    set_language("zh_CN")

    chapters = get_chapters()
    chapter_titles = [c.title for c in chapters]
    assert "双面板基础" in chapter_titles
    assert "文件操作" in chapter_titles
    assert "标签页管理" in chapter_titles
    assert "路径导航" in chapter_titles
    assert "视图模式与布局" in chapter_titles
    assert "文件查看与编辑" in chapter_titles
    assert "系统工具与维护" in chapter_titles
    assert "高级功能与帮助" in chapter_titles
    assert "教程完成与下一步" in chapter_titles

    steps = get_tutorial_steps()
    assert len(steps) > 0

    # Test key step titles
    step_titles = [s.title for s in steps]
    assert "双面板概述" in step_titles
    assert "切换活动面板" in step_titles
    assert "新建文件夹" in step_titles
    assert "复制到目标面板" in step_titles
    assert "移动 / 重命名" in step_titles
    assert "删除文件" in step_titles
    assert "打开新标签页" in step_titles
    assert "锁定与保护标签页" in step_titles
    assert "输入完整路径并跳转" in step_titles
    assert "通用文件查看器" in step_titles
    assert "内置文本编辑器" in step_titles
    assert "系统状态监控" in step_titles
    assert "磁盘空间分析器" in step_titles
    assert "最近修改的文件" in step_titles
    assert "系统清理" in step_titles
    assert "应用程序卸载" in step_titles
    assert "路径收藏夹" in step_titles
    assert "快捷过滤与快速定位" in step_titles
    assert "恭喜！" in step_titles

    # Verify all 32 steps have Chinese characters in their title and description
    def has_chinese(text: str) -> bool:
        return any("\u4e00" <= c <= "\u9fff" for c in text)

    assert len(steps) == 32
    for s in steps:
        assert has_chinese(s.title), f"Step {s.id} title missing Chinese: {s.title}"
        assert has_chinese(s.description), f"Step {s.id} desc missing Chinese: {s.description}"

    # Verify dual menu and shortcut notation in key step descriptions
    step_dict = {s.id: s for s in steps}
    assert "新建目录" in step_dict["file_ops_mkdir"].description and "F7" in step_dict["file_ops_mkdir"].description
    assert "新建标签页" in step_dict["tab_new"].description
    assert "锁定此标签" in step_dict["tab_lock"].description and ("⌘K" in step_dict["tab_lock"].description or "Ctrl+K" in step_dict["tab_lock"].description)
    assert "路径收藏夹" in step_dict["nav_hotlist"].description and ("⌘D" in step_dict["nav_hotlist"].description or "Ctrl+D" in step_dict["nav_hotlist"].description)
    assert "常用标签组" in step_dict["tab_favorite"].description and ("⌘⇧D" in step_dict["tab_favorite"].description or "Ctrl+Shift+D" in step_dict["tab_favorite"].description)
    assert "返回上级目录" in step_dict["nav_parent"].description
    assert "输入完整路径并跳转" in step_dict["nav_edit_path"].description and ("⌘⇧G" in step_dict["nav_edit_path"].description or "Ctrl+Shift+G" in step_dict["nav_edit_path"].description)
    assert "返回历史" in step_dict["nav_history_prev"].description and "触控板" in step_dict["nav_history_prev"].description
    assert "快速搜索" in step_dict["nav_quick_search"].description and "拼音" in step_dict["nav_quick_search"].description and ("⌘S" in step_dict["nav_quick_search"].description or "Ctrl+S" in step_dict["nav_quick_search"].description)
    assert "缩略图视图" in step_dict["view_thumbnails"].description
    assert "显示 → 详细信息" in step_dict["view_columns"].description and ("⌘F2" in step_dict["view_columns"].description or "Ctrl+F2" in step_dict["view_columns"].description)
    assert "显示 → 完整" not in step_dict["view_columns"].description
    assert "主工具栏胶囊控件" in step_dict["system_status"].description and ("⌘⇧M" in step_dict["system_status"].description or "Ctrl+Shift+M" in step_dict["system_status"].description)
    assert "磁盘空间分析器" in step_dict["disk_analyzer"].description
    assert "查看最近修改的文件/文件夹" in step_dict["recent_changes"].description
    assert "系统清理" in step_dict["system_cleaner"].description
    assert "卸载 App" in step_dict["app_uninstaller"].description
    assert "Google Drive" in step_dict["advanced_portal"].description

    # Toast and command descriptions
    assert tr("Please follow the tutorial step before using this shortcut.") == "请先完成当前教程步骤，再使用此快捷键。"
    assert tr("Interactive tutorial") == "交互式教程"
    assert tr("History Back") == "返回历史"
    assert tr("History Forward") == "前进历史"


def test_tutorial_card_translations(qtbot):
    """Verify tutorial card badge, button labels, and prompt text under zh_CN."""
    set_language("zh_CN")

    card = TutorialCard()
    qtbot.addWidget(card)

    steps = get_tutorial_steps()
    first_step = steps[0]
    card.set_step_info(1, len(steps), first_step)

    # Step badge translation with interpolation
    assert card.step_badge.text() == f"步骤 1 / {len(steps)}"
    assert safe_tr("Step %d / %d", 2, 5) == "步骤 2 / 5"

    # Buttons
    assert card.exit_btn.text() == "退出"
    assert card.back_btn.text() == "上一步"
    assert card.skip_btn.text() == "跳过"
    assert card.next_btn.text() == "下一步"

    # Prompt
    assert "请尝试按下快捷键" in card.interactive_prompt_label.text()

    # Finish button on last step
    last_step = steps[-1]
    card.set_step_info(len(steps), len(steps), last_step)
    assert card.next_btn.text() == "完成"


def test_tutorial_welcome_dialog_translations(qtbot):
    """Verify welcome onboarding dialog text under zh_CN."""
    set_language("zh_CN")

    dlg = TutorialWelcomeDialog()
    qtbot.addWidget(dlg)

    assert dlg.windowTitle() == "欢迎使用 ATBCmder"
    assert dlg.header_label.text() == "欢迎使用 ATBCmder！"
    assert "2 分钟" in dlg.subtitle_label.text()
    assert dlg.later_btn.text() == "稍后再说"
    assert dlg.start_btn.text() == "开始导览"

    bullet_texts = [lbl.text() for lbl in dlg.bullet_labels]
    assert len(bullet_texts) == 8
    assert "双面板浏览与切换" in bullet_texts
    assert "安全文件操作（新建文件夹、复制、移动）" in bullet_texts
    assert "标签页管理与书签" in bullet_texts
    assert "快速路径导航与历史记录" in bullet_texts
    assert "视图模式与布局切换" in bullet_texts
    assert "系统工具（状态诊断、磁盘分析、系统清理、应用卸载）" in bullet_texts

    assert "交互式教程" in dlg.reminder_label.text()


def test_tutorial_switch_language_live(qtbot):
    """Verify that switching language live dynamically retranslates card and dialog."""
    set_language("en")
    card = TutorialCard()
    qtbot.addWidget(card)

    steps_en = get_tutorial_steps()
    card.set_step_info(1, len(steps_en), steps_en[0])
    assert "Step 1 /" in card.step_badge.text()
    assert card.exit_btn.text() == "Exit"
    assert card.back_btn.text() == "Back"

    # Switch to zh_CN
    set_language("zh_CN")
    card.retranslate_ui()
    assert "步骤 1 /" in card.step_badge.text()
    assert card.exit_btn.text() == "退出"
    assert card.back_btn.text() == "上一步"

    # Switch back to en
    set_language("en")
    card.retranslate_ui()
    assert "Step 1 /" in card.step_badge.text()
    assert card.exit_btn.text() == "Exit"
    assert card.back_btn.text() == "Back"
