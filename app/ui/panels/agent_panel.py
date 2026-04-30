"""左侧 Agent 控制面板：模式切换 + 筛选条件 + 进度流 + 操作按钮"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget,
    QTextEdit, QLineEdit, QPushButton, QGroupBox, QFormLayout,
    QDoubleSpinBox, QCheckBox,
)
from PySide6.QtCore import Signal
from PySide6.QtGui import QFont

from app.agent.screener import ScreenCriteria


class AgentPanel(QWidget):
    """左侧面板，宽度固定 350px。"""

    run_requested = Signal(str, dict, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(350)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self._mode_tabs = QTabWidget()
        self._mode_tabs.setTabPosition(QTabWidget.North)
        self._mode_tabs.setFixedHeight(40)
        self._mode_tabs.addTab(QWidget(), "⚡ 全自动")
        self._mode_tabs.addTab(QWidget(), "📋 股票池")
        self._mode_tabs.addTab(QWidget(), "💬 对话")
        layout.addWidget(self._mode_tabs)

        self._pool_group = QGroupBox("股票池")
        pool_layout = QVBoxLayout(self._pool_group)
        self._pool_input = QLineEdit()
        self._pool_input.setPlaceholderText("600519, 000001, 002415 ...")
        pool_layout.addWidget(self._pool_input)
        self._pool_group.setVisible(False)
        layout.addWidget(self._pool_group)

        self._filter_group = QGroupBox("▼ 筛选条件")
        self._filter_group.setCheckable(True)
        self._filter_group.setChecked(False)
        filter_layout = QFormLayout(self._filter_group)

        self._cap_min = QDoubleSpinBox()
        self._cap_min.setRange(0, 100000)
        self._cap_min.setValue(20.0)
        self._cap_min.setSuffix(" 亿")

        self._cap_max = QDoubleSpinBox()
        self._cap_max.setRange(0, 100000)
        self._cap_max.setValue(2000.0)
        self._cap_max.setSuffix(" 亿")

        self._turnover_min = QDoubleSpinBox()
        self._turnover_min.setRange(0, 100)
        self._turnover_min.setValue(1.0)
        self._turnover_min.setSuffix(" %")

        self._turnover_max = QDoubleSpinBox()
        self._turnover_max.setRange(0, 100)
        self._turnover_max.setValue(20.0)
        self._turnover_max.setSuffix(" %")

        self._pe_max = QDoubleSpinBox()
        self._pe_max.setRange(0, 1000)
        self._pe_max.setValue(100.0)

        self._exclude_st = QCheckBox("排除 ST")
        self._exclude_st.setChecked(True)
        self._exclude_bse = QCheckBox("排除北交所")
        self._exclude_bse.setChecked(True)
        self._exclude_kechuang = QCheckBox("排除科创板")

        filter_layout.addRow("总市值（最小）:", self._cap_min)
        filter_layout.addRow("总市值（最大）:", self._cap_max)
        filter_layout.addRow("换手率（最小）:", self._turnover_min)
        filter_layout.addRow("换手率（最大）:", self._turnover_max)
        filter_layout.addRow("PE 最大值:", self._pe_max)
        filter_layout.addRow(self._exclude_st)
        filter_layout.addRow(self._exclude_bse)
        filter_layout.addRow(self._exclude_kechuang)
        layout.addWidget(self._filter_group)

        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("输入问题（对话模式）...")
        layout.addWidget(self._chat_input)

        self._progress_view = QTextEdit()
        self._progress_view.setReadOnly(True)
        self._progress_view.setFixedHeight(220)
        self._progress_view.setFont(QFont("Menlo", 10))
        layout.addWidget(self._progress_view)

        layout.addStretch()

        self._run_btn = QPushButton("▶  开始分析")
        self._run_btn.setFixedHeight(36)
        self._run_btn.clicked.connect(self._on_run_clicked)
        layout.addWidget(self._run_btn)

        self._mode_tabs.currentChanged.connect(self._on_mode_changed)

    def _on_mode_changed(self, idx: int):
        self._pool_group.setVisible(idx == 1)
        self._filter_group.setVisible(idx != 2)
        self._chat_input.setVisible(idx == 2)

    def _on_run_clicked(self):
        mode_map = {0: "auto", 1: "pool", 2: "chat"}
        mode = mode_map[self._mode_tabs.currentIndex()]

        criteria = {}
        if mode != "chat":
            sc = ScreenCriteria(
                market_cap_min=self._cap_min.value(),
                market_cap_max=self._cap_max.value(),
                turnover_min=self._turnover_min.value(),
                turnover_max=self._turnover_max.value(),
                pe_max=self._pe_max.value(),
                exclude_st=self._exclude_st.isChecked(),
                exclude_bse=self._exclude_bse.isChecked(),
                exclude_kechuang=self._exclude_kechuang.isChecked(),
            )
            criteria = sc.to_dict()

        pool_symbols = []
        if mode == "pool":
            raw = self._pool_input.text()
            pool_symbols = [s.strip() for s in raw.replace("，", ",").split(",") if s.strip()]

        if mode == "chat":
            task_text = self._chat_input.text().strip()
            if not task_text:
                return

        self._run_btn.setEnabled(False)
        self.run_requested.emit(mode, criteria, pool_symbols)

    def append_progress(self, msg: str):
        self._progress_view.append(f"• {msg}")
        self._progress_view.verticalScrollBar().setValue(
            self._progress_view.verticalScrollBar().maximum()
        )

    def set_running(self, running: bool):
        self._run_btn.setEnabled(not running)
        self._run_btn.setText("⏹ 停止" if running else "▶  开始分析")

    def get_chat_input(self) -> str:
        return self._chat_input.text().strip()
