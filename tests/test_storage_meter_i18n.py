"""Capacity states use complete translated sentences and retain full details."""
from atbcmder.ui.storage_meter import MacStorageMeter
from atbcmder.core.i18n import tr


def test_storage_unknown_is_not_zero_free(qtbot):
    meter = MacStorageMeter()
    qtbot.addWidget(meter)
    meter.set_usage(0, 0)
    assert meter.text() == tr("Capacity unavailable")
    meter.set_usage(100_000_000_000, 100_000_000_000)
    assert meter.percentage() == 100
    assert meter.description() != tr("Capacity unavailable")
    assert "0.0 GB" in meter.description()


def test_storage_full_negative_and_large_values(qtbot):
    meter = MacStorageMeter()
    qtbot.addWidget(meter)
    for used, total in ((-1, -2), (-1, 100_000_000_000), (10**18, 10**18), (2**64, 2**64 + 100)):
        meter.set_usage(used, total)
        assert 0 <= meter.percentage() <= 100
        assert "-" not in meter.text()
    meter.set_usage(5_000_000_000, 0)
    assert meter.text() == "5.0 GB used"


def test_storage_description_survives_compact_mode(qtbot, monkeypatch):
    import atbcmder.ui.storage_meter as module
    meter = MacStorageMeter()
    qtbot.addWidget(meter)
    meter.set_usage(50_000_000_000, 100_000_000_000)
    description = meter.description()
    meter.set_compact(True)
    assert meter.description() == description
    assert meter.accessibleDescription() == description
    translations = {"{free} free of {total}": "可用 {free}，共 {total}", "{free} available": "可用 {free}"}
    monkeypatch.setattr(module, "tr", lambda value: translations.get(value, value))
    meter.retranslate_ui()
    assert meter.text() == "可用 50.0 GB"
    assert meter.description() == "可用 50.0 GB，共 100.0 GB"
