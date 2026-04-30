"""右侧结果展示面板：全自动 | 股票池 | 详情（三个独立 Tab）"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QTextEdit, QLabel, QPushButton,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor

STRATEGY_LABELS = {
    "ma_cross": "双均线交叉",
    "macd": "MACD",
    "rsi": "RSI",
    "bollinger": "布林带",
    "kdj": "KDJ",
    "vol_ma_cross": "量价均线",
    "trend_pullback": "趋势回调",
}

_COLS = ["代码", "名称", "评分", "信号", "回测收益%", "共识", "置信度%", "推荐理由"]


def _make_rec_table() -> QTableWidget:
    t = QTableWidget(0, 8)
    t.setHorizontalHeaderLabels(_COLS)
    t.horizontalHeader().setSectionResizeMode(7, QHeaderView.Stretch)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.verticalHeader().setVisible(False)
    return t


class ResultPanel(QWidget):
    import_to_pool = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._row_signals: dict[str, dict[int, dict]] = {"auto": {}, "pool": {}}
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self._tabs = QTabWidget()

        # ── 全自动结果 Tab ────────────────────────────────────────────
        auto_widget = QWidget()
        auto_layout = QVBoxLayout(auto_widget)
        auto_layout.setContentsMargins(2, 2, 2, 2)
        auto_layout.setSpacing(4)

        self._auto_table = _make_rec_table()
        self._auto_table.cellClicked.connect(
            lambda r, c: self._on_cell_clicked("auto", r, c)
        )
        auto_layout.addWidget(self._auto_table)

        auto_bottom = QHBoxLayout()
        self._auto_summary = QLabel("等待分析...")
        self._auto_summary.setStyleSheet("color: #a6e3a1; padding: 2px;")
        self._import_btn = QPushButton("→ 导入到股票池")
        self._import_btn.setFixedWidth(120)
        self._import_btn.setToolTip("将全自动结果导入股票池做进一步多策略分析")
        self._import_btn.setEnabled(False)
        self._import_btn.clicked.connect(self._on_import_clicked)
        auto_bottom.addWidget(self._auto_summary)
        auto_bottom.addStretch()
        auto_bottom.addWidget(self._import_btn)
        auto_layout.addLayout(auto_bottom)
        self._tabs.addTab(auto_widget, "⚡ 全自动")

        # ── 股票池结果 Tab ────────────────────────────────────────────
        pool_widget = QWidget()
        pool_layout = QVBoxLayout(pool_widget)
        pool_layout.setContentsMargins(2, 2, 2, 2)
        pool_layout.setSpacing(4)

        self._pool_table = _make_rec_table()
        self._pool_table.cellClicked.connect(
            lambda r, c: self._on_cell_clicked("pool", r, c)
        )
        pool_layout.addWidget(self._pool_table)

        pool_bottom = QHBoxLayout()
        self._pool_summary = QLabel("等待分析...")
        self._pool_summary.setStyleSheet("color: #a6e3a1; padding: 2px;")
        pool_bottom.addWidget(self._pool_summary)
        pool_bottom.addStretch()
        pool_layout.addLayout(pool_bottom)
        self._tabs.addTab(pool_widget, "📋 股票池")

        # ── 详情 Tab ──────────────────────────────────────────────────
        detail_widget = QWidget()
        detail_layout = QVBoxLayout(detail_widget)
        detail_layout.setContentsMargins(4, 4, 4, 4)
        detail_layout.setSpacing(6)

        self._detail_view = QTextEdit()
        self._detail_view.setReadOnly(True)
        self._detail_view.setMaximumHeight(160)
        detail_layout.addWidget(self._detail_view)

        detail_layout.addWidget(QLabel("策略信号明细："))
        self._signal_table = QTableWidget(0, 3)
        self._signal_table.setHorizontalHeaderLabels(["策略", "信号", "说明"])
        self._signal_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self._signal_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._signal_table.verticalHeader().setVisible(False)
        detail_layout.addWidget(self._signal_table)
        detail_layout.addStretch()
        self._tabs.addTab(detail_widget, "📄 详情")

        layout.addWidget(self._tabs)

    # ── 公共接口 ──────────────────────────────────────────────────────

    def add_recommendation(self, data: dict, mode: str = "auto"):
        table   = self._auto_table   if mode == "auto" else self._pool_table
        summary = self._auto_summary if mode == "auto" else self._pool_summary

        row = table.rowCount()
        table.insertRow(row)

        consensus        = data.get("consensus", "")
        strategy_signals = data.get("strategy_signals") or {}
        self._row_signals[mode][row] = strategy_signals

        items = [
            data.get("code", ""),
            data.get("name", ""),
            str(round(data.get("score", 0), 1)),
            data.get("signal", ""),
            str(round(data.get("backtest_return", 0), 2)),
            consensus,
            str(round(data.get("confidence", 0), 1)),
            data.get("reason", ""),
        ]
        for col, text in enumerate(items):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            if col == 3:  # 信号列（Chinese convention: buy=red, sell=green）
                if "买入" in text:
                    item.setForeground(QColor("#f38ba8"))
                elif "卖出" in text:
                    item.setForeground(QColor("#a6e3a1"))
            elif col == 5:  # 共识列
                if "看涨" in text:
                    item.setForeground(QColor("#a6e3a1"))
                elif "看跌" in text:
                    item.setForeground(QColor("#f38ba8"))
                else:
                    item.setForeground(QColor("#6c7086"))
            table.setItem(row, col, item)

        summary.setText(f"共 {table.rowCount()} 只候选")
        if mode == "auto":
            self._import_btn.setEnabled(True)
        self._tabs.setCurrentIndex(0 if mode == "auto" else 1)

    def clear_results(self, mode: str = None):
        """mode=None 清空全部；mode='auto'/'pool' 只清对应 Tab。"""
        if mode is None or mode == "auto":
            self._auto_table.setRowCount(0)
            self._row_signals["auto"].clear()
            self._auto_summary.setText("等待分析...")
            self._auto_summary.setStyleSheet("color: #a6e3a1; padding: 2px;")
            self._import_btn.setEnabled(False)
        if mode is None or mode == "pool":
            self._pool_table.setRowCount(0)
            self._row_signals["pool"].clear()
            self._pool_summary.setText("等待分析...")
            self._pool_summary.setStyleSheet("color: #a6e3a1; padding: 2px;")
        self._detail_view.clear()
        self._signal_table.setRowCount(0)

    def set_error(self, msg: str, mode: str = "auto"):
        summary = self._auto_summary if mode == "auto" else self._pool_summary
        summary.setText(f"错误：{msg}")
        summary.setStyleSheet("color: #f38ba8; padding: 2px;")

    # ── 内部事件 ──────────────────────────────────────────────────────

    def _on_cell_clicked(self, mode: str, row: int, col: int):
        table          = self._auto_table if mode == "auto" else self._pool_table
        reason_item    = table.item(row, 7)
        code_item      = table.item(row, 0)
        name_item      = table.item(row, 1)
        consensus_item = table.item(row, 5)
        confidence_item = table.item(row, 6)
        if not reason_item:
            return
        consensus_text = ""
        if consensus_item and consensus_item.text():
            consensus_text = (
                f"\n共识：{consensus_item.text()}"
                f"（置信度 {confidence_item.text()}%）"
            )
        self._detail_view.setPlainText(
            f"【{name_item.text()} ({code_item.text()})】{consensus_text}\n\n"
            f"{reason_item.text()}"
        )
        self._populate_signal_table(self._row_signals[mode].get(row, {}))
        self._tabs.setCurrentIndex(2)  # 跳到详情 Tab

    def _populate_signal_table(self, signals: dict):
        self._signal_table.setRowCount(0)
        signal_colors = {"买入": "#a6e3a1", "卖出": "#f38ba8", "无信号": "#6c7086"}
        signal_desc = {
            "买入": "当前触发买入信号",
            "卖出": "当前触发卖出信号",
            "无信号": "当前无明确信号",
        }
        for key, label in STRATEGY_LABELS.items():
            sig = signals.get(key, "无信号") if signals else "无信号"
            r   = self._signal_table.rowCount()
            self._signal_table.insertRow(r)
            color = QColor(signal_colors.get(sig, "#6c7086"))
            for col_idx, text in enumerate([label, sig, signal_desc.get(sig, "")]):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if col_idx == 1:
                    item.setForeground(color)
                self._signal_table.setItem(r, col_idx, item)

    def _on_import_clicked(self):
        codes = []
        for row in range(self._auto_table.rowCount()):
            item = self._auto_table.item(row, 0)
            if item and item.text():
                codes.append(item.text())
        if codes:
            self.import_to_pool.emit(codes)
