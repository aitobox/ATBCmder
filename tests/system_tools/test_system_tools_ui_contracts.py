"""Exercise unavailable metrics, partial analysis and live system-tools translation."""

from atbcmder.core import i18n
from atbcmder.core.atbsys.schemas import AnalyzeTree, DiskInfo, StatusSnapshot
from atbcmder.ui.system_tools.clean_panel import CleanPanel
from atbcmder.ui.system_tools.disk_analyze_panel import DiskAnalyzePanel
from atbcmder.ui.system_tools.uninstall_panel import UninstallPanel
from atbcmder.ui.system_tools.system_status_panel import SystemStatusPanel


def test_partial_analysis_does_not_claim_complete(qapp) -> None:
    panel = DiskAnalyzePanel()
    panel.set_tree_data(AnalyzeTree.from_json({"scan_status": "partial", "root": "/fixture", "nodes": []}))
    assert panel.status_label.text() != i18n.tr("Analysis complete.")
    panel.close()


def test_system_tools_can_retranslate_existing_controls(qapp, tmp_path) -> None:
    i18n.setup(language="en")
    panels = [CleanPanel(whitelist_file=tmp_path / "whitelist"), UninstallPanel(), DiskAnalyzePanel()]
    try:
        i18n.setup(language="zh_CN")
        for panel in panels:
            panel.retranslate_ui()
        assert panels[0].close_button.text() == i18n.tr("Close")
        assert panels[1].close_button.text() == i18n.tr("Close")
        assert panels[2].btn_close.text() == i18n.tr("Close")
    finally:
        i18n.setup(language="en")
        for panel in panels:
            panel.close()


def test_free_space_uses_explicit_available_value(qapp) -> None:
    panel = SystemStatusPanel()
    panel._update_disks([DiskInfo.from_json({"mount": "/", "total_gb": 100, "used_gb": 50, "free_gb": 25})])
    assert panel.disk_table.item(0, 3).text() == "25.0 GB"
    panel.close()
