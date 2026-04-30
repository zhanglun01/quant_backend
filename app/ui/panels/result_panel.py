"""右侧结果展示面板：推荐列表 + 详情"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QTextEdit, QLabel,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor


class ResultPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self._tabs = QTabWidget()

        self._rec_table = QTableWidget(0, 6)
        self._rec_table.setHorizontalHeaderLabels(
            ["代码", "名称", "评分", "信号", "回测收益%", "推荐理由"]
        )
        self._rec_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self._rec_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._rec_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._rec_table.verticalHeader().setVisible(False)
        self._rec_table.cellClicked.connect(self._on_cell_clicked)
        self._tabs.addTab(self._rec_table, "推荐列表")

        self._detail_view = QTextEdit()
        self._detail_view.setReadOnly(True)
        self._tabs.addTab(self._detail_view, "详情")

        layout.addWidget(self._tabs)

        self._summary_label = QLabel("等待分析...")
        self._summary_label.setStyleSheet("color: #a6e3a1; padding: 4px;")
        layout.addWidget(self._summary_label)

    def add_recommendation(self, data: dict):
        row = self._rec_table.rowCount()
        self._rec_table.insertRow(row)

        items = [
            data.get("code", ""),
            data.get("name", ""),
            str(round(data.get("score", 0), 1)),
            data.get("signal", ""),
            str(round(data.get("backtest_return", 0), 2)),
            data.get("reason", ""),
        ]
        for col, text in enumerate(items):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            if col == 3:
                if "买入" in text:
                    item.setForeground(QColor("#f38ba8"))
                elif "卖出" in text:
                    item.setForeground(QColor("#a6e3a1"))
            self._rec_table.setItem(row, col, item)

        total = self._rec_table.rowCount()
        self._summary_label.setText(f"共找到 {total} 只候选股票")
        self._tabs.setCurrentIndex(0)

    def clear_results(self):
        self._rec_table.setRowCount(0)
        self._detail_view.clear()
        self._summary_label.setText("等待分析...")

    def set_error(self, msg: str):
        self._summary_label.setText(f"错误：{msg}")
        self._summary_label.setStyleSheet("color: #f38ba8; padding: 4px;")

    def _on_cell_clicked(self, row: int, col: int):
        reason_item = self._rec_table.item(row, 5)
        code_item = self._rec_table.item(row, 0)
        name_item = self._rec_table.item(row, 1)
        if reason_item:
            self._detail_view.setPlainText(
                f"【{name_item.text()} ({code_item.text()})】\n\n"
                f"{reason_item.text()}"
            )
            self._tabs.setCurrentIndex(1)
