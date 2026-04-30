"""API Key + 模型配置对话框"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QComboBox, QPushButton, QMessageBox,
)
from PySide6.QtCore import Qt
import anthropic

from app.agent.config_manager import load_config, save_config

AVAILABLE_MODELS = [
    "claude-sonnet-4-6",
    "claude-opus-4-7",
    "claude-haiku-4-5-20251001",
]


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setFixedSize(420, 220)
        self._config = load_config()
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        key_row = QHBoxLayout()
        self._key_edit = QLineEdit(self._config.get("api_key", ""))
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("sk-ant-...")
        self._test_btn = QPushButton("测试连接")
        self._test_btn.setFixedWidth(90)
        self._test_btn.clicked.connect(self._test_connection)
        key_row.addWidget(self._key_edit)
        key_row.addWidget(self._test_btn)
        form.addRow("API Key:", key_row)

        self._model_combo = QComboBox()
        self._model_combo.addItems(AVAILABLE_MODELS)
        current_model = self._config.get("model", AVAILABLE_MODELS[0])
        idx = self._model_combo.findText(current_model)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        form.addRow("模型:", self._model_combo)

        layout.addLayout(form)
        layout.addStretch()

        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        save_btn = QPushButton("保存")
        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self._save)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _save(self):
        self._config["api_key"] = self._key_edit.text().strip()
        self._config["model"] = self._model_combo.currentText()
        save_config(self._config)
        self.accept()

    def _test_connection(self):
        key = self._key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "提示", "请先填写 API Key")
            return
        try:
            client = anthropic.Anthropic(api_key=key)
            client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=10,
                messages=[{"role": "user", "content": "hi"}],
            )
            QMessageBox.information(self, "成功", "API Key 连接测试成功！")
        except Exception as e:
            QMessageBox.critical(self, "失败", f"连接失败：{e}")
