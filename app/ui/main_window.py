"""主窗口 —— 两栏布局：左侧 AgentPanel + 右侧 ResultPanel"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QStatusBar, QPushButton, QLabel,
)
from PySide6.QtCore import Qt

from app.ui.panels.agent_panel import AgentPanel
from app.ui.panels.result_panel import ResultPanel
from app.ui.panels.settings_dialog import SettingsDialog
from app.agent.config_manager import load_config, get_api_key
from app.agent.runner import AgentRunner, AgentWorker
from app.agent.modes.auto_mode import build_task as auto_build_task
from app.agent.modes.pool_mode import build_task as pool_build_task
from app.agent.modes.chat_mode import build_task as chat_build_task


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("量化分析 Agent")
        self.resize(1400, 900)
        self.setMinimumSize(1100, 700)
        self._worker: AgentWorker | None = None
        self._runner: AgentRunner | None = None
        self._init_runner()
        self._init_ui()

    def _init_runner(self):
        cfg = load_config()
        if cfg.get("api_key"):
            self._runner = AgentRunner(config=cfg)

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(4)

        toolbar = QHBoxLayout()
        title = QLabel("📊  量化策略 Agent  │  数据来源：akshare  │  本工具仅供学习，不构成投资建议")
        title.setStyleSheet("color: #6c7086; font-size: 11px;")
        toolbar.addWidget(title)
        toolbar.addStretch()
        settings_btn = QPushButton("⚙ 设置")
        settings_btn.setFixedWidth(70)
        settings_btn.clicked.connect(self._open_settings)
        toolbar.addWidget(settings_btn)
        root_layout.addLayout(toolbar)

        splitter = QSplitter(Qt.Horizontal)
        self._agent_panel = AgentPanel()
        self._result_panel = ResultPanel()
        splitter.addWidget(self._agent_panel)
        splitter.addWidget(self._result_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 1050])
        root_layout.addWidget(splitter, stretch=1)

        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._update_status_bar()

        self._agent_panel.run_requested.connect(self._on_run_requested)
        self._agent_panel.stop_requested.connect(self._on_stop_requested)
        self._result_panel.import_to_pool.connect(self._agent_panel.set_pool_symbols)

    def _update_status_bar(self):
        has_key = bool(get_api_key())
        cfg = load_config()
        model = cfg.get("model", "未配置")
        if has_key:
            self._status_bar.showMessage(
                f"就绪  │  模型：{model}  │  数据：akshare  │  本地运行"
            )
        else:
            self._status_bar.showMessage(
                "⚠ 未配置 API Key，请点击右上角「⚙ 设置」"
            )

    def _open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec():
            self._init_runner()
            self._update_status_bar()

    def _on_run_requested(self, mode: str, criteria: dict, pool_symbols: list):
        if not self._runner:
            self._agent_panel.append_progress("⚠ 请先在设置中配置 API Key")
            self._agent_panel.set_running(False)
            return

        if mode == "auto":
            task = auto_build_task(criteria)
        elif mode == "pool":
            task = pool_build_task(pool_symbols, criteria)
        else:
            task = chat_build_task(self._agent_panel.get_chat_input())
            if not task:
                self._agent_panel.set_running(False)
                return

        self._result_panel.clear_results(mode)
        self._agent_panel.set_running(True)
        self._status_bar.showMessage(f"Agent 运行中（模式：{mode}）...")

        self._worker = AgentWorker(self._runner, task, mode, criteria)
        self._worker.progress_signal.connect(self._agent_panel.append_progress)
        _mode = mode  # capture for lambda
        self._worker.result_signal.connect(
            lambda data: self._result_panel.add_recommendation(data, _mode)
        )
        self._worker.error_signal.connect(self._on_agent_error)
        self._worker.done_signal.connect(self._on_agent_done)
        self._worker.start()

    def _on_stop_requested(self):
        if self._worker and self._worker.isRunning():
            self._worker.request_stop()
            self._agent_panel.append_progress("⏹ 正在停止，等待当前步骤完成...")
            self._status_bar.showMessage("正在停止...")

    def _on_agent_error(self, msg: str):
        mode = self._worker.mode if self._worker else "auto"
        self._agent_panel.append_progress(f"❌ 错误：{msg}")
        self._result_panel.set_error(msg, mode)

    def _on_agent_done(self):
        self._agent_panel.set_running(False)
        self._status_bar.showMessage("分析完成")
