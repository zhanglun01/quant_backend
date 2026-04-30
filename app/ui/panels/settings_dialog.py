"""API Key + 模型配置对话框 — 多厂商版"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLineEdit, QComboBox, QPushButton, QMessageBox, QLabel,
)
from PySide6.QtCore import Qt

from app.agent.config_manager import load_config, save_config
from app.agent.runner import PROVIDER_BASE_URLS

# 各厂商预设模型列表
PROVIDER_MODELS = {
    "anthropic": [
        "claude-sonnet-4-6",
        "claude-opus-4-7",
        "claude-haiku-4-5-20251001",
        "claude-3-5-sonnet-20241022",
        "claude-3-5-haiku-20241022",
        "claude-3-opus-20240229",
    ],
    "openai": [
        "gpt-4o",
        "gpt-4o-mini",
        "o3-mini",
        "o1",
        "o1-mini",
        "gpt-4-turbo",
    ],
    "deepseek": [
        "deepseek-v4-pro",
        "deepseek-v4-flash",
        "deepseek-chat",          # DeepSeek-V3
        "deepseek-reasoner",      # DeepSeek-R1
        "deepseek-v3-0324",
        "deepseek-r1-0528",
    ],
    "gemini": [
        "gemini-2.0-flash",
        "gemini-2.0-flash-thinking-exp",
        "gemini-1.5-pro",
        "gemini-1.5-flash",
    ],
    "custom": [],
}

PROVIDER_LABELS = {
    "anthropic": "Anthropic (Claude)",
    "openai":    "OpenAI (GPT / o 系列)",
    "deepseek":  "DeepSeek",
    "gemini":    "Google Gemini",
    "custom":    "自定义",
}

PROVIDER_KEY_HINTS = {
    "anthropic": "sk-ant-api03-...",
    "openai":    "sk-...",
    "deepseek":  "sk-...",
    "gemini":    "AIza...",
    "custom":    "API Key",
}


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(480)
        self._config = load_config()
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)

        # ── Provider ───────────────────────────────────────────────
        self._provider_combo = QComboBox()
        for key, label in PROVIDER_LABELS.items():
            self._provider_combo.addItem(label, key)
        saved_provider = self._config.get("provider", "anthropic")
        idx = self._provider_combo.findData(saved_provider)
        self._provider_combo.setCurrentIndex(max(idx, 0))
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        form.addRow("厂商:", self._provider_combo)

        # ── API Key ────────────────────────────────────────────────
        key_row = QHBoxLayout()
        self._key_edit = QLineEdit(self._config.get("api_key", ""))
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._test_btn = QPushButton("测试")
        self._test_btn.setFixedWidth(60)
        self._test_btn.clicked.connect(self._test_connection)
        key_row.addWidget(self._key_edit)
        key_row.addWidget(self._test_btn)
        form.addRow("API Key:", key_row)

        # ── Base URL ───────────────────────────────────────────────
        self._url_label = QLabel("Base URL:")
        self._url_edit = QLineEdit(self._config.get("base_url", ""))
        self._url_edit.setPlaceholderText("留空使用厂商默认地址")
        form.addRow(self._url_label, self._url_edit)

        # ── 模型 ───────────────────────────────────────────────────
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)           # 允许手动输入任意模型名
        self._model_combo.setInsertPolicy(QComboBox.InsertAtTop)
        form.addRow("模型:", self._model_combo)

        layout.addLayout(form)

        hint = QLabel("提示：模型名可直接手动输入，下拉仅为快捷选项")
        hint.setStyleSheet("color: #6c7086; font-size: 11px;")
        layout.addWidget(hint)
        layout.addStretch()

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        save_btn   = QPushButton("保存")
        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self._save)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        # 初始化 provider 相关显示
        self._on_provider_changed()

    def _current_provider(self) -> str:
        return self._provider_combo.currentData()

    def _on_provider_changed(self):
        provider = self._current_provider()

        # 更新 API Key 提示
        self._key_edit.setPlaceholderText(PROVIDER_KEY_HINTS.get(provider, "API Key"))

        # Base URL 行：自定义厂商始终显示，其他厂商也显示（方便代理）
        preset_url = PROVIDER_BASE_URLS.get(provider) or ""
        if not self._url_edit.text():
            self._url_edit.setPlaceholderText(preset_url or "留空使用默认地址")

        # 刷新模型列表
        current_model = self._model_combo.currentText()
        self._model_combo.clear()
        models = PROVIDER_MODELS.get(provider, [])
        self._model_combo.addItems(models)

        # 尝试恢复上次选择的模型
        saved_model = self._config.get("model", "")
        if saved_model and self._model_combo.findText(saved_model) < 0:
            self._model_combo.insertItem(0, saved_model)
        idx = self._model_combo.findText(saved_model or (models[0] if models else ""))
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        elif current_model:
            self._model_combo.setCurrentText(current_model)

    def _save(self):
        provider = self._current_provider()
        self._config["provider"] = provider
        self._config["api_key"]  = self._key_edit.text().strip()
        self._config["base_url"] = self._url_edit.text().strip()
        self._config["model"]    = self._model_combo.currentText().strip()
        save_config(self._config)
        self.accept()

    def _test_connection(self):
        provider = self._current_provider()
        key      = self._key_edit.text().strip()
        base_url = self._url_edit.text().strip()
        model    = self._model_combo.currentText().strip()

        if not key:
            QMessageBox.warning(self, "提示", "请先填写 API Key")
            return
        try:
            if provider == "anthropic":
                import anthropic as _ant
                client = _ant.Anthropic(api_key=key)
                client.messages.create(
                    model="claude-haiku-4-5-20251001",
                    max_tokens=10,
                    messages=[{"role": "user", "content": "hi"}],
                )
            else:
                from openai import OpenAI
                from app.agent.runner import PROVIDER_BASE_URLS
                url = base_url or PROVIDER_BASE_URLS.get(provider)
                kwargs = {"api_key": key}
                if url:
                    kwargs["base_url"] = url
                client = OpenAI(**kwargs)
                client.chat.completions.create(
                    model=model,
                    max_tokens=10,
                    messages=[{"role": "user", "content": "hi"}],
                )
            QMessageBox.information(self, "成功", "连接测试成功！")
        except Exception as e:
            QMessageBox.critical(self, "失败", f"连接失败：{e}")
