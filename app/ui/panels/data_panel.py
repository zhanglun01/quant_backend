"""数据管理面板"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QComboBox,
    QTableWidget, QTableWidgetItem, QProgressBar,
    QDateEdit, QMessageBox, QSplitter, QTextEdit,
)
from PySide6.QtCore import Qt, QThread, Signal, QDate
from PySide6.QtGui import QColor

import pandas as pd
from datetime import datetime

from app.data import manager


class FetchWorker(QThread):
    progress = Signal(str)
    finished = Signal(pd.DataFrame)
    error = Signal(str)

    def __init__(self, code, start_date, end_date, adjust):
        super().__init__()
        self.code = code
        self.start_date = start_date
        self.end_date = end_date
        self.adjust = adjust

    def run(self):
        try:
            self.progress.emit(
                f"正在从网络实时获取 {self.code} 数据"
                f"（{self.start_date} ~ {self.end_date}）…"
            )
            # 每次都直接从网络拉取，不使用本地缓存
            df = manager.update_stock_data(
                self.code,
                start_date=self.start_date,
                end_date=self.end_date,
                adjust=self.adjust,
                progress_cb=lambda msg: self.progress.emit(msg),
            )
            self.finished.emit(df)
        except Exception as e:
            self.error.emit(str(e))


class StockListWorker(QThread):
    progress = Signal(str)
    finished = Signal(pd.DataFrame)
    error = Signal(str)

    def run(self):
        try:
            self.progress.emit("正在更新股票列表…")
            df = manager.update_stock_list(progress_cb=lambda m: self.progress.emit(m))
            self.finished.emit(df)
        except Exception as e:
            self.error.emit(str(e))


class DataPanel(QWidget):
    data_loaded = Signal(str, pd.DataFrame)   # code, df

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stock_list = pd.DataFrame()
        self._preview_df: pd.DataFrame = pd.DataFrame()
        self._preview_page: int = 0
        self._page_size: int = 50
        self._init_ui()
        self._load_local_list()

    def _init_ui(self):
        main_layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        main_layout.addWidget(splitter)

        # ── 左侧：股票列表 ──────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(8)

        grp_list = QGroupBox("股票列表")
        g_layout = QVBoxLayout(grp_list)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索代码或名称…")
        self.search_input.textChanged.connect(self._filter_list)
        g_layout.addWidget(self.search_input)

        self.stock_table = QTableWidget()
        self.stock_table.setColumnCount(3)
        self.stock_table.setHorizontalHeaderLabels(["代码", "名称", "市场"])
        self.stock_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.stock_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.stock_table.setAlternatingRowColors(True)
        self.stock_table.setStyleSheet(
            "QTableWidget { alternate-background-color: #252535; }"
        )
        self.stock_table.horizontalHeader().setStretchLastSection(True)
        self.stock_table.setColumnWidth(0, 70)
        self.stock_table.setColumnWidth(1, 110)
        self.stock_table.itemDoubleClicked.connect(self._on_stock_selected)
        g_layout.addWidget(self.stock_table)

        btn_update_list = QPushButton("更新股票列表")
        btn_update_list.clicked.connect(self._update_stock_list)
        g_layout.addWidget(btn_update_list)

        left_layout.addWidget(grp_list)
        splitter.addWidget(left)

        # ── 右侧：数据操作 ──────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setSpacing(10)

        # 数据获取
        grp_fetch = QGroupBox("数据获取")
        fetch_layout = QVBoxLayout(grp_fetch)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("股票代码:"))
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("如 600519")
        self.code_input.setMaximumWidth(120)
        row1.addWidget(self.code_input)
        row1.addWidget(QLabel("复权:"))
        self.adjust_combo = QComboBox()
        self.adjust_combo.addItems(["前复权(qfq)", "后复权(hfq)", "不复权"])
        row1.addWidget(self.adjust_combo)
        row1.addStretch()
        fetch_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("开始日期:"))
        self.start_date = QDateEdit()
        self.start_date.setDate(QDate.currentDate().addMonths(-1))
        self.start_date.setCalendarPopup(True)
        row2.addWidget(self.start_date)
        row2.addWidget(QLabel("结束日期:"))
        self.end_date = QDateEdit()
        self.end_date.setDate(QDate.currentDate())
        self.end_date.setCalendarPopup(True)
        row2.addWidget(self.end_date)
        row2.addStretch()
        fetch_layout.addLayout(row2)

        btn_layout = QHBoxLayout()
        self.btn_fetch = QPushButton("获取/更新数据")
        self.btn_fetch.clicked.connect(self._fetch_data)
        self.btn_load = QPushButton("加载本地数据")
        self.btn_load.clicked.connect(self._load_data)
        btn_layout.addWidget(self.btn_fetch)
        btn_layout.addWidget(self.btn_load)
        btn_layout.addStretch()
        fetch_layout.addLayout(btn_layout)

        right_layout.addWidget(grp_fetch)

        # 进度与状态
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setTextVisible(False)
        right_layout.addWidget(self.progress_bar)

        self.status_label = QLabel("就绪")
        self.status_label.setStyleSheet("color: #a6e3a1; font-size: 12px;")
        right_layout.addWidget(self.status_label)

        # 本地缓存数据
        grp_cache = QGroupBox("本地已缓存数据")
        cache_layout = QVBoxLayout(grp_cache)
        self.cache_table = QTableWidget()
        self.cache_table.setColumnCount(4)
        self.cache_table.setHorizontalHeaderLabels(["代码", "最早日期", "最新日期", "记录数"])
        self.cache_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.cache_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.cache_table.horizontalHeader().setStretchLastSection(True)
        self.cache_table.itemDoubleClicked.connect(self._on_cache_selected)
        cache_layout.addWidget(self.cache_table)

        btn_refresh_cache = QPushButton("刷新缓存列表")
        btn_refresh_cache.clicked.connect(self._refresh_cache_list)
        cache_layout.addWidget(btn_refresh_cache)
        right_layout.addWidget(grp_cache)

        # 数据预览
        self._grp_preview = QGroupBox("数据预览")
        preview_layout = QVBoxLayout(self._grp_preview)

        # 分页控件
        page_ctrl = QHBoxLayout()
        self.btn_prev_page = QPushButton("◀ 上一页")
        self.btn_prev_page.setEnabled(False)
        self.btn_prev_page.setMaximumWidth(90)
        self.btn_prev_page.clicked.connect(self._prev_page)
        self.page_info_label = QLabel("--")
        self.page_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_info_label.setStyleSheet("color: #89b4fa; font-size: 12px;")
        self.btn_next_page = QPushButton("下一页 ▶")
        self.btn_next_page.setEnabled(False)
        self.btn_next_page.setMaximumWidth(90)
        self.btn_next_page.clicked.connect(self._next_page)

        page_size_label = QLabel("每页:")
        page_size_label.setStyleSheet("color: #6c7086; font-size: 11px;")
        self.page_size_combo = QComboBox()
        self.page_size_combo.addItems(["50", "100", "200", "500", "1000"])
        self.page_size_combo.setMaximumWidth(60)
        self.page_size_combo.setCurrentIndex(0)
        self.page_size_combo.currentTextChanged.connect(self._on_page_size_changed)

        page_ctrl.addWidget(self.btn_prev_page)
        page_ctrl.addStretch()
        page_ctrl.addWidget(self.page_info_label)
        page_ctrl.addStretch()
        page_ctrl.addWidget(self.btn_next_page)
        page_ctrl.addSpacing(16)
        page_ctrl.addWidget(page_size_label)
        page_ctrl.addWidget(self.page_size_combo)
        preview_layout.addLayout(page_ctrl)

        self.preview_table = QTableWidget()
        self.preview_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        preview_layout.addWidget(self.preview_table)
        right_layout.addWidget(self._grp_preview)

        splitter.addWidget(right)
        splitter.setSizes([250, 750])

        self._refresh_cache_list()

    # ── 股票列表操作 ─────────────────────────────
    def _load_local_list(self):
        df = manager.get_stock_list(force_update=False)
        self._stock_list = df
        self._render_stock_list(df)

    def _render_stock_list(self, df: pd.DataFrame):
        self.stock_table.setRowCount(len(df))
        for i, row in df.iterrows():
            self.stock_table.setItem(i, 0, QTableWidgetItem(str(row["code"])))
            self.stock_table.setItem(i, 1, QTableWidgetItem(str(row["name"])))
            market = str(row.get("market", ""))
            market_item = QTableWidgetItem(market)
            if market == "港股":
                market_item.setForeground(QColor("#f9e2af"))
            self.stock_table.setItem(i, 2, market_item)
        self.stock_table.resizeColumnsToContents()

    def _filter_list(self, text: str):
        text = text.strip().lower()
        if text == "" or self._stock_list.empty:
            self._render_stock_list(self._stock_list)
            return
        mask = (
            self._stock_list["code"].str.contains(text, case=False) |
            self._stock_list["name"].str.contains(text, case=False) |
            self._stock_list.get("market", pd.Series("", index=self._stock_list.index)).str.contains(text, case=False)
        )
        self._render_stock_list(self._stock_list[mask].reset_index(drop=True))

    def _on_stock_selected(self, item):
        row = item.row()
        code = self.stock_table.item(row, 0).text()
        self.code_input.setText(code)

    def _update_stock_list(self):
        self.status_label.setText("正在更新股票列表…")
        self.progress_bar.setVisible(True)
        self._list_worker = StockListWorker()
        self._list_worker.progress.connect(self.status_label.setText)
        self._list_worker.finished.connect(self._on_list_updated)
        self._list_worker.error.connect(self._on_error)
        self._list_worker.start()

    def _on_list_updated(self, df: pd.DataFrame):
        self.progress_bar.setVisible(False)
        self._stock_list = df
        self._render_stock_list(df)
        self.status_label.setText(f"股票列表已更新，共 {len(df)} 只")

    # ── 数据获取 ──────────────────────────────────
    def _get_adjust(self):
        t = self.adjust_combo.currentText()
        if "qfq" in t:
            return "qfq"
        elif "hfq" in t:
            return "hfq"
        return ""

    def _fetch_data(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.warning(self, "提示", "请输入股票代码")
            return
        start = self.start_date.date().toString("yyyy-MM-dd")
        end = self.end_date.date().toString("yyyy-MM-dd")
        self.btn_fetch.setEnabled(False)
        self.btn_load.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText(f"正在实时获取 {code} 数据…")
        self._worker = FetchWorker(code, start, end, self._get_adjust())
        self._worker.progress.connect(self.status_label.setText)
        self._worker.finished.connect(self._on_data_fetched)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _load_data(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.warning(self, "提示", "请输入股票代码")
            return
        from app.data.storage import load_daily_data
        start = self.start_date.date().toString("yyyy-MM-dd")
        end = self.end_date.date().toString("yyyy-MM-dd")
        df = load_daily_data(code, start, end)
        if df.empty:
            self.status_label.setText(f"{code} 本地无数据，请先获取")
        else:
            self._on_data_fetched(df)

    def _on_data_fetched(self, df: pd.DataFrame):
        self.btn_fetch.setEnabled(True)
        self.btn_load.setEnabled(True)
        self.progress_bar.setVisible(False)
        if df.empty:
            self.status_label.setText("未获取到数据")
            return
        code = df["code"].iloc[0] if "code" in df.columns else self.code_input.text()
        self.status_label.setText(
            f"{code} 数据加载完成，共 {len(df)} 条，"
            f"{str(df['date'].min())[:10]} ~ {str(df['date'].max())[:10]}"
        )
        self._show_preview(df)
        self._refresh_cache_list()
        self.data_loaded.emit(code, df)

    def _on_error(self, msg: str):
        self.btn_fetch.setEnabled(True)
        self.btn_load.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.status_label.setText(f"错误: {msg}")
        QMessageBox.critical(self, "错误", msg)

    # ── 预览 ──────────────────────────────────────
    def _on_page_size_changed(self, text: str):
        """切换每页条数：重置到第1页重新渲染"""
        try:
            self._page_size = int(text)
        except ValueError:
            return
        self._preview_page = 0
        self._render_preview_page()

    def _show_preview(self, df: pd.DataFrame):
        """存储数据并从第 1 页开始展示（按日期倒序）"""
        self._preview_df = df.sort_values("date", ascending=False).reset_index(drop=True)
        self._preview_page = 0
        self._render_preview_page()

    def _render_preview_page(self):
        """渲染当前分页内容"""
        df = self._preview_df
        if df.empty:
            return

        total = len(df)
        total_pages = max(1, (total + self._page_size - 1) // self._page_size)
        page = self._preview_page
        start = page * self._page_size
        end = min(start + self._page_size, total)
        page_df = df.iloc[start:end].copy()
        page_df["date"] = page_df["date"].astype(str).str[:10]

        COL_LABELS = {
            "date": "日期",
            "open": "开盘价",
            "high": "最高价",
            "low": "最低价",
            "close": "收盘价",
            "volume": "成交量",
            "pct_change": "涨跌幅(%)",
        }
        cols = [c for c in COL_LABELS if c in page_df.columns]
        self.preview_table.setColumnCount(len(cols))
        self.preview_table.setHorizontalHeaderLabels([COL_LABELS[c] for c in cols])
        self.preview_table.setRowCount(len(page_df))
        for i, (_, row) in enumerate(page_df[cols].iterrows()):
            for j, col in enumerate(cols):
                val = row[col]
                text = f"{val:.4f}" if isinstance(val, float) else str(val)
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == "pct_change" and isinstance(val, float):
                    item.setForeground(QColor("#f38ba8" if val < 0 else "#a6e3a1"))
                self.preview_table.setItem(i, j, item)
        self.preview_table.resizeColumnsToContents()

        self._grp_preview.setTitle(
            f"数据预览  第 {start + 1}~{end} 条 / 共 {total} 条（按日期倒序）"
        )
        self.page_info_label.setText(f"第 {page + 1} / {total_pages} 页")
        self.btn_prev_page.setEnabled(page > 0)
        self.btn_next_page.setEnabled(page < total_pages - 1)

    def _prev_page(self):
        if self._preview_page > 0:
            self._preview_page -= 1
            self._render_preview_page()

    def _next_page(self):
        total = len(self._preview_df)
        total_pages = max(1, (total + self._page_size - 1) // self._page_size)
        if self._preview_page < total_pages - 1:
            self._preview_page += 1
            self._render_preview_page()

    def _refresh_cache_list(self):
        codes = manager.list_cached_stocks()
        self.cache_table.setRowCount(len(codes))
        for i, code in enumerate(codes):
            info = manager.get_data_info(code)
            self.cache_table.setItem(i, 0, QTableWidgetItem(code))
            self.cache_table.setItem(i, 1, QTableWidgetItem(str(info.get("min_date", "") or "")[:10]))
            self.cache_table.setItem(i, 2, QTableWidgetItem(str(info.get("max_date", "") or "")[:10]))
            self.cache_table.setItem(i, 3, QTableWidgetItem(str(info.get("rows", 0))))
        self.cache_table.resizeColumnsToContents()

    def _on_cache_selected(self, item):
        row = item.row()
        code = self.cache_table.item(row, 0).text()
        self.code_input.setText(code)
        self._load_data()
