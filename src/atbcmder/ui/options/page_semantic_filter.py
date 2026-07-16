"""Options page for Spotlight semantic filtering and AI providers."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import tr
from atbcmder.ui.options.base_page import BaseOptionsPage


_PROVIDER_DEFAULTS = {
    "gemini": ("gemini-3.1-flash-lite", "https://generativelanguage.googleapis.com/v1beta"),
    "openai": ("gpt-4.1-mini", "https://api.openai.com/v1"),
    "deepseek": ("deepseek-chat", "https://api.deepseek.com/v1"),
}


class SemanticFilterPage(BaseOptionsPage):
    page_title = "Semantic Filter"
    page_category = "Tools"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider_values: dict[str, dict[str, str]] = {}
        self._active_provider = "gemini"
        self._loading = False
        self._build_ui()
        self.load_settings()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._general_group = QGroupBox(self)
        general_form = QFormLayout(self._general_group)
        self._enabled_check = QCheckBox(self._general_group)
        self._templates_enabled_check = QCheckBox(self._general_group)
        self._ai_enabled_check = QCheckBox(self._general_group)
        self._completion_limit_spin = QSpinBox(self._general_group)
        self._completion_limit_spin.setRange(1, 20)
        self._max_results_spin = QSpinBox(self._general_group)
        self._max_results_spin.setRange(100, 100_000)
        self._max_results_spin.setSingleStep(100)
        self._max_results_label = QLabel(self._general_group)
        self._completion_limit_label = QLabel(self._general_group)
        general_form.addRow(self._enabled_check)
        general_form.addRow(self._templates_enabled_check)
        general_form.addRow(self._ai_enabled_check)
        general_form.addRow(self._completion_limit_label, self._completion_limit_spin)
        general_form.addRow(self._max_results_label, self._max_results_spin)
        layout.addWidget(self._general_group)

        self._provider_group = QGroupBox(self)
        provider_form = QFormLayout(self._provider_group)
        self._provider_combo = QComboBox(self._provider_group)
        self._provider_combo.addItems(["Gemini", "OpenAI", "DeepSeek"])
        self._model_combo = QComboBox(self._provider_group)
        self._model_combo.setEditable(True)
        self._model_combo.addItems([
            "gemini-3.1-flash-lite",
            "gemini-2.5-flash-lite",
            "gpt-4.1-mini",
            "gpt-4o-mini",
            "deepseek-chat",
            "deepseek-reasoner",
        ])
        self._base_url_edit = QLineEdit(self._provider_group)
        self._api_key_edit = QLineEdit(self._provider_group)
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._provider_label = QLabel(self._provider_group)
        self._model_label = QLabel(self._provider_group)
        self._base_url_label = QLabel(self._provider_group)
        self._api_key_label = QLabel(self._provider_group)
        provider_form.addRow(self._provider_label, self._provider_combo)
        provider_form.addRow(self._model_label, self._model_combo)
        provider_form.addRow(self._base_url_label, self._base_url_edit)
        provider_form.addRow(self._api_key_label, self._api_key_edit)
        layout.addWidget(self._provider_group)

        self._timeouts_group = QGroupBox(self)
        timeout_form = QFormLayout(self._timeouts_group)
        self._ai_timeout_spin = QSpinBox(self._timeouts_group)
        self._ai_timeout_spin.setRange(5, 120)
        self._mdfind_timeout_spin = QSpinBox(self._timeouts_group)
        self._mdfind_timeout_spin.setRange(5, 300)
        self._ai_timeout_label = QLabel(self._timeouts_group)
        self._mdfind_timeout_label = QLabel(self._timeouts_group)
        timeout_form.addRow(self._ai_timeout_label, self._ai_timeout_spin)
        timeout_form.addRow(self._mdfind_timeout_label, self._mdfind_timeout_spin)
        layout.addWidget(self._timeouts_group)
        layout.addStretch()

        self._enabled_check.toggled.connect(self.mark_dirty)
        self._templates_enabled_check.toggled.connect(self.mark_dirty)
        self._ai_enabled_check.toggled.connect(self._on_ai_enabled_changed)
        self._completion_limit_spin.valueChanged.connect(self.mark_dirty)
        self._max_results_spin.valueChanged.connect(self.mark_dirty)
        self._ai_timeout_spin.valueChanged.connect(self.mark_dirty)
        self._mdfind_timeout_spin.valueChanged.connect(self.mark_dirty)
        self._provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self._model_combo.currentTextChanged.connect(self.mark_dirty)
        self._base_url_edit.textChanged.connect(self.mark_dirty)
        self._api_key_edit.textChanged.connect(self.mark_dirty)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._general_group.setTitle(tr("Semantic Filter"))
        self._enabled_check.setText(tr("Enable Semantic Filter"))
        self._templates_enabled_check.setText(tr("Enable command templates"))
        self._ai_enabled_check.setText(tr("Enable AI fallback"))
        self._completion_limit_label.setText(tr("Completion candidates:"))
        self._max_results_label.setText(tr("Maximum results:"))
        self._provider_group.setTitle(tr("AI Provider"))
        self._provider_label.setText(tr("Provider:"))
        self._model_label.setText(tr("Model:"))
        self._base_url_label.setText(tr("API base URL:"))
        self._api_key_label.setText(tr("API key:"))
        self._timeouts_group.setTitle(tr("Timeouts"))
        self._ai_timeout_label.setText(tr("AI request (seconds):"))
        self._mdfind_timeout_label.setText(tr("Spotlight search (seconds):"))

    def _provider_key(self) -> str:
        return self._provider_combo.currentText().lower()

    def _capture_provider(self, provider: str) -> None:
        self._provider_values[provider] = {
            "model": self._model_combo.currentText().strip(),
            "base_url": self._base_url_edit.text().strip(),
            "api_key": self._api_key_edit.text(),
        }

    def _show_provider(self, provider: str) -> None:
        values = self._provider_values.get(provider)
        if values is None:
            model, base_url = _PROVIDER_DEFAULTS[provider]
            values = {"model": model, "base_url": base_url, "api_key": ""}
            self._provider_values[provider] = values
        self._model_combo.setCurrentText(values["model"])
        self._base_url_edit.setText(values["base_url"])
        self._api_key_edit.setText(values["api_key"])

    def _on_provider_changed(self, _display_name: str) -> None:
        if self._loading:
            return
        self._capture_provider(self._active_provider)
        self._active_provider = self._provider_key()
        self._loading = True
        self._show_provider(self._active_provider)
        self._loading = False
        self.mark_dirty()

    def _on_ai_enabled_changed(self, enabled: bool) -> None:
        self._provider_group.setEnabled(enabled)
        self._timeouts_group.setEnabled(enabled)
        self.mark_dirty()

    def load_settings(self) -> None:
        self._loading = True
        self._provider_values = {}
        for provider, (default_model, default_url) in _PROVIDER_DEFAULTS.items():
            self._provider_values[provider] = {
                "model": str(self._cfg.get(
                    "semantic_filter", f"{provider}_model", default=default_model
                )),
                "base_url": str(self._cfg.get(
                    "semantic_filter", f"{provider}_base_url", default=default_url
                )),
                "api_key": str(self._cfg.get(
                    "semantic_filter", f"{provider}_api_key", default=""
                )),
            }
        self._enabled_check.setChecked(bool(
            self._cfg.get("semantic_filter", "enabled", default=True)
        ))
        self._templates_enabled_check.setChecked(bool(
            self._cfg.get("semantic_filter", "templates_enabled", default=True)
        ))
        self._completion_limit_spin.setValue(int(
            self._cfg.get("semantic_filter", "completion_limit", default=8)
        ))
        self._ai_enabled_check.setChecked(bool(
            self._cfg.get("semantic_filter", "ai_enabled", default=True)
        ))
        self._max_results_spin.setValue(int(
            self._cfg.get("semantic_filter", "max_results", default=5000)
        ))
        self._ai_timeout_spin.setValue(int(
            self._cfg.get("semantic_filter", "ai_timeout_seconds", default=20)
        ))
        self._mdfind_timeout_spin.setValue(int(
            self._cfg.get("semantic_filter", "mdfind_timeout_seconds", default=30)
        ))
        self._active_provider = str(
            self._cfg.get("semantic_filter", "provider", default="gemini")
        ).lower()
        display_name = {"gemini": "Gemini", "openai": "OpenAI", "deepseek": "DeepSeek"}
        self._provider_combo.setCurrentText(display_name.get(self._active_provider, "Gemini"))
        self._show_provider(self._active_provider)
        self._provider_group.setEnabled(self._ai_enabled_check.isChecked())
        self._timeouts_group.setEnabled(self._ai_enabled_check.isChecked())
        self._loading = False
        self.mark_clean()

    def save_settings(self) -> None:
        self._capture_provider(self._active_provider)
        self._cfg.set("semantic_filter", "enabled", self._enabled_check.isChecked())
        self._cfg.set(
            "semantic_filter", "templates_enabled", self._templates_enabled_check.isChecked()
        )
        self._cfg.set(
            "semantic_filter", "completion_limit", self._completion_limit_spin.value()
        )
        self._cfg.set("semantic_filter", "ai_enabled", self._ai_enabled_check.isChecked())
        self._cfg.set("semantic_filter", "provider", self._provider_key())
        self._cfg.set("semantic_filter", "max_results", self._max_results_spin.value())
        self._cfg.set("semantic_filter", "ai_timeout_seconds", self._ai_timeout_spin.value())
        self._cfg.set(
            "semantic_filter", "mdfind_timeout_seconds", self._mdfind_timeout_spin.value()
        )
        for provider, values in self._provider_values.items():
            self._cfg.set("semantic_filter", f"{provider}_model", values["model"])
            self._cfg.set("semantic_filter", f"{provider}_base_url", values["base_url"])
            self._cfg.set("semantic_filter", f"{provider}_api_key", values["api_key"])
        self._cfg.save()
        self.mark_clean()
