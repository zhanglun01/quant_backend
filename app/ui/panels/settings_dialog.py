"""API Key + 模型配置对话框 — 多厂商版"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLineEdit, QComboBox, QPushButton, QMessageBox, QLabel,
)
from PySide6.QtCore import Qt, QThread, Signal

from app.agent.config_manager import load_config, save_config
from app.agent.runner import PROVIDER_BASE_URLS

# 各厂商兜底模型列表（无网络或 API Key 时使用）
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
        "deepseek-chat",
        "deepseek-reasoner",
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


class _ModelFetcher(QThread):
    """后台线程：调用各厂商 API 拉取可用模型列表"""
    finished = Signal(list)   # 成功：返回模型 ID 列表
    failed   = Signal(str)    # 失败：返回错误信息

    def __init__(self, provider, api_key, base_url, parent=None):
        super().__init__(parent)
        self.provider = provider
        self.api_key  = api_key
        self.base_url = base_url

    def run(self):
        try:
            models = self._fetch()
            self.finished.emit(models)
        except Exception as e:
            self.failed.emit(str(e))

    def _fetch(self) -> list:
        if self.provider == "anthropic":
            import anthropic as _ant
            client = _ant.Anthropic(api_key=self.api_key)
            page = client.models.list(limit=100)
            ids = [m.id for m in page.data]
        else:
            from openai import OpenAI
            url = self.base_url or PROVIDER_BASE_URLS.get(self.provider)
            kwargs = {"api_key": self.api_key}
            if url:
                kwargs["base_url"] = url
            client = OpenAI(**kwargs)
            resp = client.models.list()
            ids = sorted({m.id for m in resp.data})

        # 过滤掉 embedding / tts / whisper 等非对话模型
        _skip = ("embedding", "tts", "whisper", "dall-e", "babbage",
                 "davinci", "curie", "ada", "moderation", "vision")
        ids = [i for i in ids if not any(s in i.lower() for s in _skip)]
        return ids


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(500)
        self._config = load_config()
        self._fetcher = None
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
        self._test_btn.setFixedWidth(56)
        self._test_btn.clicked.connect(self._test_connection)
        key_row.addWidget(self._key_edit)
        key_row.addWidget(self._test_btn)
        form.addRow("API Key:", key_row)

        # ── Base URL ───────────────────────────────────────────────
        self._url_edit = QLineEdit(self._config.get("base_url", ""))
        self._url_edit.setPlaceholderText("留空使用厂商默认地址")
        form.addRow("Base URL:", self._url_edit)

        # ── 模型 ───────────────────────────────────────────────────
        model_row = QHBoxLayout()
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.InsertAtTop)
        self._refresh_btn = QPushButton("↻ 刷新")
        self._refresh_btn.setFixedWidth(64)
        self._refresh_btn.setToolTip("调用厂商 API 拉取最新模型列表（需先填 API Key）")
        self._refresh_btn.clicked.connect(self._fetch_models)
        model_row.addWidget(self._model_combo)
        model_row.addWidget(self._refresh_btn)
        form.addRow("模型:", model_row)

        layout.addLayout(form)

        self._hint = QLabel("提示：模型名可直接输入；点「↻ 刷新」从厂商 API 拉取最新列表")
        self._hint.setStyleSheet("color: #6c7086; font-size: 11px;")
        layout.addWidget(self._hint)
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

        self._on_provider_changed()

    # ── 内部工具 ───────────────────────────────────────────────────

    def _current_provider(self) -> str:
        return self._provider_combo.currentData()

    def _on_provider_changed(self):
        provider = self._current_provider()
        self._key_edit.setPlaceholderText(PROVIDER_KEY_HINTS.get(provider, "API Key"))

        preset_url = PROVIDER_BASE_URLS.get(provider) or ""
        if not self._url_edit.text():
            self._url_edit.setPlaceholderText(preset_url or "留空使用默认地址")

        self._populate_models(PROVIDER_MODELS.get(provider, []))

    def _populate_models(self, models: list):
        saved_model   = self._config.get("model", "")
        current_text  = self._model_combo.currentText()
        keep = saved_model or current_text

        self._model_combo.clear()
        self._model_combo.addItems(models)

        if keep and self._model_combo.findText(keep) < 0:
            self._model_combo.insertItem(0, keep)
        target_idx = self._model_combo.findText(keep)
        if target_idx >= 0:
            self._model_combo.setCurrentIndex(target_idx)

    # ── 动态拉取模型 ───────────────────────────────────────────────

    def _fetch_models(self):
        key = self._key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "提示", "请先填写 API Key 再刷新")
            return

        self._refresh_btn.setEnabled(False)
        self._refresh_btn.setText("...")
        self._hint.setText("正在从厂商 API 拉取模型列表…")

        provider = self._current_provider()
        base_url = self._url_edit.text().strip()

        self._fetcher = _ModelFetcher(provider, key, base_url, parent=self)
        self._fetcher.finished.connect(self._on_models_fetched)
        self._fetcher.failed.connect(self._on_fetch_failed)
        self._fetcher.start()

    def _on_models_fetched(self, models: list):
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText("↻ 刷新")
        if models:
            self._populate_models(models)
            self._hint.setText(f"已从 API 拉取 {len(models)} 个模型")
        else:
            self._hint.setText("未获取到可用模型，已保留本地列表")

    def _on_fetch_failed(self, error: str):
        self._refresh_btn.setEnabled(True)
        self._refresh_btn.setText("↻ 刷新")
        self._hint.setText(f"拉取失败，已保留本地列表")
        QMessageBox.warning(self, "拉取失败", f"无法获取模型列表：\n{error}")

    # ── 保存 / 测试 ────────────────────────────────────────────────

    def _save(self):
        self._config["provider"] = self._current_provider()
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
