"""Options page for Spotlight semantic filtering and AI providers."""
from __future__ import annotations

import shiboken6
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from atbcmder.core.i18n import safe_tr, tr
from atbcmder.core.llm_config import LlmConfig
from atbcmder.core.semantic_filter import AIProviderSettings, SemanticAIClient
from atbcmder.platform import capabilities
from atbcmder.ui.options.base_page import BaseOptionsPage
from atbcmder.utils.qt_utils import (
    delete_thread_when_finished,
    retire_cancelled_thread,
    safe_disconnect,
)


_PROVIDER_DEFAULTS = {
    "gemini": (
        "gemini-3.1-flash-lite",
        "https://generativelanguage.googleapis.com/v1beta",
        ("gemini-3.1-flash-lite", "gemini-2.5-flash-lite"),
    ),
    "openai": (
        "gpt-4.1-mini",
        "https://api.openai.com/v1",
        ("gpt-4.1-mini", "gpt-4.1", "gpt-4o", "gpt-4o-mini"),
    ),
    "deepseek": (
        "deepseek-chat",
        "https://api.deepseek.com/v1",
        ("deepseek-chat", "deepseek-reasoner"),
    ),
    "github": (
        "gpt-4.1-mini",
        "https://models.github.ai/inference",
        ("gpt-4.1-mini", "gpt-4.1", "gpt-4o"),
    ),
    "groq": (
        "llama-3.3-70b-versatile",
        "https://api.groq.com/openai/v1",
        ("llama-3.3-70b-versatile", "llama-3.1-8b-instant"),
    ),
    "openrouter": (
        "deepseek/deepseek-chat",
        "https://openrouter.ai/api/v1",
        (
            "deepseek/deepseek-chat",
            "qwen/qwen3-32b",
            "mistralai/mistral-small-3.1-24b-instruct",
            "moonshotai/kimi-k2",
        ),
    ),
    "custom": ("", "", ()),
}

_PROVIDERS = (
    ("gemini", "Gemini"),
    ("openai", "OpenAI"),
    ("deepseek", "DeepSeek"),
    ("github", "GitHub Models"),
    ("groq", "Groq"),
    ("openrouter", "OpenRouter"),
    ("custom", "Custom OpenAI-compatible"),
)


class _ProviderTestWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, settings: AIProviderSettings) -> None:
        super().__init__()
        self._settings = settings

    def run(self) -> None:
        if self.isInterruptionRequested():
            return
        try:
            query = SemanticAIClient(self._settings).translate("files modified today")
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))
            return
        if not self.isInterruptionRequested():
            self.succeeded.emit(query)


def _retire_provider_workers(workers: set[_ProviderTestWorker]) -> None:
    """Disconnect signals and safely retire any in-flight provider test workers."""
    for worker in list(workers):
        workers.discard(worker)
        if not shiboken6.isValid(worker):
            continue
        worker.blockSignals(True)
        for sig in (
            getattr(worker, "succeeded", None),
            getattr(worker, "failed", None),
            getattr(worker, "finished", None),
        ):
            if sig is not None:
                safe_disconnect(sig)
        if isinstance(worker, QThread):
            worker.requestInterruption()
            retire_cancelled_thread(worker, 200)


class SemanticFilterPage(BaseOptionsPage):
    page_title = "Semantic Filter"
    page_category = "Tools"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._provider_values: dict[str, dict[str, str]] = {}
        self._test_workers: set[_ProviderTestWorker] = set()
        self._active_provider = "gemini"
        self._loading = False
        self._plaintext_warned = False
        self.destroyed.connect(
            lambda _obj=None, workers=self._test_workers: _retire_provider_workers(workers)
        )
        self._build_ui()
        self.load_settings()

    def closeEvent(self, event) -> None:
        _retire_provider_workers(self._test_workers)
        super().closeEvent(event)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        self._general_group = QGroupBox(self)
        general_form = QFormLayout(self._general_group)
        self._enabled_check = QCheckBox(self._general_group)
        self._templates_enabled_check = QCheckBox(self._general_group)
        self._ai_enabled_check = QCheckBox(self._general_group)
        self._completion_limit_spin = QSpinBox(self._general_group)
        self._completion_limit_spin.setRange(1, 20)
        self._history_limit_spin = QSpinBox(self._general_group)
        self._history_limit_spin.setRange(1, 100_000)
        self._history_limit_spin.setSingleStep(100)
        self._max_results_spin = QSpinBox(self._general_group)
        self._max_results_spin.setRange(100, 100_000)
        self._max_results_spin.setSingleStep(100)
        self._max_results_label = QLabel(self._general_group)
        self._completion_limit_label = QLabel(self._general_group)
        self._history_limit_label = QLabel(self._general_group)
        general_form.addRow(self._enabled_check)
        general_form.addRow(self._templates_enabled_check)
        general_form.addRow(self._ai_enabled_check)
        general_form.addRow(self._completion_limit_label, self._completion_limit_spin)
        general_form.addRow(self._history_limit_label, self._history_limit_spin)
        general_form.addRow(self._max_results_label, self._max_results_spin)
        layout.addWidget(self._general_group)

        self._provider_group = QGroupBox(self)
        provider_form = QFormLayout(self._provider_group)
        self._provider_combo = QComboBox(self._provider_group)
        for key, display_name in _PROVIDERS:
            self._provider_combo.addItem(tr(display_name), key)  # i18n: dynamic
        self._model_combo = QComboBox(self._provider_group)
        self._model_combo.setEditable(True)
        self._base_url_edit = QLineEdit(self._provider_group)
        self._base_url_edit.setMinimumWidth(380)
        self._api_key_edit = QLineEdit(self._provider_group)
        self._api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._test_button = QPushButton(self._provider_group)
        self._test_result_label = QLabel(self._provider_group)
        self._test_result_label.setWordWrap(True)
        self._provider_label = QLabel(self._provider_group)
        self._model_label = QLabel(self._provider_group)
        self._base_url_label = QLabel(self._provider_group)
        self._api_key_label = QLabel(self._provider_group)
        provider_form.addRow(self._provider_label, self._provider_combo)
        provider_form.addRow(self._model_label, self._model_combo)
        provider_form.addRow(self._base_url_label, self._base_url_edit)
        provider_form.addRow(self._api_key_label, self._api_key_edit)
        provider_form.addRow(self._test_button, self._test_result_label)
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
        self._history_limit_spin.valueChanged.connect(self.mark_dirty)
        self._max_results_spin.valueChanged.connect(self.mark_dirty)
        self._ai_timeout_spin.valueChanged.connect(self.mark_dirty)
        self._mdfind_timeout_spin.valueChanged.connect(self.mark_dirty)
        self._provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self._model_combo.currentTextChanged.connect(self.mark_dirty)
        self._base_url_edit.textChanged.connect(self.mark_dirty)
        self._api_key_edit.textChanged.connect(self.mark_dirty)
        self._test_button.clicked.connect(self._test_provider)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self._general_group.setTitle(tr("Semantic Filter"))
        self._enabled_check.setText(tr("Enable Semantic Filter"))
        self._templates_enabled_check.setText(tr("Enable command templates"))
        self._ai_enabled_check.setText(tr("Enable AI fallback"))
        self._completion_limit_label.setText(tr("Completion candidates:"))
        self._history_limit_label.setText(tr("Command history entries:"))
        self._max_results_label.setText(tr("Maximum results:"))
        self._provider_group.setTitle(tr("AI Provider"))
        self._provider_label.setText(tr("Provider:"))
        self._model_label.setText(tr("Model:"))
        self._base_url_label.setText(tr("API base URL:"))
        self._api_key_label.setText(tr("API key:"))
        self._test_button.setText(tr("Test Model API"))
        self._timeouts_group.setTitle(tr("Timeouts"))
        self._ai_timeout_label.setText(tr("AI request (seconds):"))
        self._mdfind_timeout_label.setText(
            tr("Spotlight search (seconds):")
            if capabilities.feature_available(capabilities.SPOTLIGHT_SEARCH)
            else tr("File search (seconds):")
        )
        self._provider_combo.blockSignals(True)
        try:
            for i in range(self._provider_combo.count()):
                key = self._provider_combo.itemData(i)
                for p_key, p_name in _PROVIDERS:
                    if p_key == key:
                        self._provider_combo.setItemText(i, tr(p_name))  # i18n: dynamic
                        break
        finally:
            self._provider_combo.blockSignals(False)

    def _provider_key(self) -> str:
        return str(self._provider_combo.currentData() or "gemini")

    def _capture_provider(self, provider: str) -> None:
        self._provider_values[provider] = {
            "model": self._model_combo.currentText().strip(),
            "base_url": self._base_url_edit.text().strip(),
            "api_key": self._api_key_edit.text(),
        }

    def _show_provider(self, provider: str) -> None:
        values = self._provider_values.get(provider)
        if values is None:
            model, base_url, _models = _PROVIDER_DEFAULTS[provider]
            values = {"model": model, "base_url": base_url, "api_key": ""}
            self._provider_values[provider] = values
        model_options = _PROVIDER_DEFAULTS[provider][2]
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.addItems(model_options)
        self._model_combo.setCurrentText(values["model"])
        self._model_combo.blockSignals(False)
        self._base_url_edit.setText(values["base_url"])
        self._api_key_edit.setText(values["api_key"])
        self._test_result_label.clear()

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

    def _test_provider(self) -> None:
        self._capture_provider(self._active_provider)
        values = self._provider_values[self._active_provider]
        if not values["api_key"] or not values["base_url"] or not values["model"]:
            self._test_result_label.setText(
                tr("API key, base URL, and model are required for testing.")
            )
            return
        settings = AIProviderSettings(
            provider=self._active_provider,
            model=values["model"],
            api_key=values["api_key"],
            base_url=values["base_url"],
            timeout_seconds=min(self._ai_timeout_spin.value(), 15),
        )
        worker = _ProviderTestWorker(settings)
        self._test_workers.add(worker)
        self._test_button.setEnabled(False)
        self._test_result_label.setText(tr("Testing Model API..."))
        worker.succeeded.connect(
            lambda query, active=worker: self._on_provider_test_succeeded(active, query)
        )
        worker.failed.connect(
            lambda message, active=worker: self._on_provider_test_failed(active, message)
        )
        worker.finished.connect(lambda active=worker: self._on_provider_test_finished(active))
        worker.start()

    def _on_provider_test_succeeded(self, worker: _ProviderTestWorker, query: str) -> None:
        if not shiboken6.isValid(self):
            return
        if worker in self._test_workers:
            self._test_result_label.setText(tr("Model API test succeeded."))

    def _on_provider_test_failed(self, worker: _ProviderTestWorker, message: str) -> None:
        if not shiboken6.isValid(self):
            return
        if worker in self._test_workers:
            self._test_result_label.setText(safe_tr("Model API test failed: %s", message))

    def _on_provider_test_finished(self, worker: _ProviderTestWorker) -> None:
        if not shiboken6.isValid(self):
            return
        self._test_workers.discard(worker)
        if not self._test_workers:
            self._test_button.setEnabled(True)
        if isinstance(worker, QThread):
            delete_thread_when_finished(worker)
        elif hasattr(worker, "deleteLater"):
            worker.deleteLater()

    def load_settings(self) -> None:
        self._loading = True
        self._provider_values = {}
        llm_cfg = LlmConfig()
        for provider, (default_model, default_url, _models) in _PROVIDER_DEFAULTS.items():
            self._provider_values[provider] = {
                "model": str(llm_cfg.get(
                    f"{provider}_model", default=default_model
                )),
                "base_url": str(llm_cfg.get(
                    f"{provider}_base_url", default=default_url
                )),
                "api_key": str(llm_cfg.get(
                    f"{provider}_api_key", default=""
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
        self._history_limit_spin.setValue(int(
            self._cfg.get("semantic_filter", "history_limit", default=1000)
        ))
        self._ai_enabled_check.setChecked(bool(
            llm_cfg.get("ai_enabled", default=True)
        ))
        self._max_results_spin.setValue(int(
            self._cfg.get("semantic_filter", "max_results", default=5000)
        ))
        self._ai_timeout_spin.setValue(int(
            llm_cfg.get("ai_timeout_seconds", default=20)
        ))
        self._mdfind_timeout_spin.setValue(int(
            self._cfg.get("semantic_filter", "mdfind_timeout_seconds", default=30)
        ))
        self._active_provider = str(
            llm_cfg.get("provider", default="gemini")
        ).lower()
        if self._active_provider not in _PROVIDER_DEFAULTS:
            self._active_provider = "gemini"
        provider_index = self._provider_combo.findData(self._active_provider)
        self._provider_combo.setCurrentIndex(max(provider_index, 0))
        self._show_provider(self._active_provider)
        self._provider_group.setEnabled(self._ai_enabled_check.isChecked())
        self._timeouts_group.setEnabled(self._ai_enabled_check.isChecked())
        self._loading = False
        self.mark_clean()

    def save_settings(self) -> None:
        self._capture_provider(self._active_provider)
        llm_cfg = LlmConfig()
        self._cfg.set("semantic_filter", "enabled", self._enabled_check.isChecked())
        self._cfg.set(
            "semantic_filter", "templates_enabled", self._templates_enabled_check.isChecked()
        )
        self._cfg.set(
            "semantic_filter", "completion_limit", self._completion_limit_spin.value()
        )
        self._cfg.set(
            "semantic_filter", "history_limit", self._history_limit_spin.value()
        )
        llm_cfg.set("ai_enabled", self._ai_enabled_check.isChecked())
        llm_cfg.set("provider", self._provider_key())
        self._cfg.set("semantic_filter", "max_results", self._max_results_spin.value())
        llm_cfg.set("ai_timeout_seconds", self._ai_timeout_spin.value())
        self._cfg.set(
            "semantic_filter", "mdfind_timeout_seconds", self._mdfind_timeout_spin.value()
        )
        for provider, values in self._provider_values.items():
            llm_cfg.set(f"{provider}_model", values["model"])
            llm_cfg.set(f"{provider}_base_url", values["base_url"])
            llm_cfg.set(f"{provider}_api_key", values["api_key"])
        self._cfg.save()
        llm_cfg.save()
        self.mark_clean()
        self._warn_if_keys_unencrypted(llm_cfg)

    def _warn_if_keys_unencrypted(self, llm_cfg: LlmConfig) -> None:
        """Tell the user (once per page) that API keys were saved without the keyring."""
        if not llm_cfg.keys_stored_in_plaintext or self._plaintext_warned:
            return
        self._plaintext_warned = True
        QMessageBox.warning(
            self,
            tr("API Keys Not Encrypted"),
            tr(
                "The system keychain is unavailable, so your API keys were saved "
                "unencrypted in atbllm.xml.\n\nThey are left out of configuration "
                "exports unless you choose to include credentials."
            ),
        )
