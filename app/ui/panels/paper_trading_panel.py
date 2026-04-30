"""模拟交易面板"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QComboBox,
    QTableWidget, QTableWidgetItem, QProgressBar,
    QSplitter, QMessageBox, QDoubleSpinBox,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

import pandas as pd

from app.config import DEFAULT_COMMISSION, DEFAULT_SLIPPAGE
from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
from app.core.paper_trader import get_account, check_latest_signal
from app.data import manager


class SignalCheckWorker(QThread):
    """后台线程：获取数据 → 检测信号 → 执行下单"""
    progress = Signal(str)
    result = Signal(int, str, object)   # signal(-1/0/1), reason, order or None
    error = Signal(str)

    def __init__(self, code: str, strategy_type: str, commission: float, slippage: float):
        super().__init__()
        self.code = code
        self.strategy_type = strategy_type
        self.commission = commission
        self.slippage = slippage

    def run(self):
        try:
            self.progress.emit(f"正在获取 {self.code} 最新数据…")
            df = manager.get_stock_data(
                self.code,
                start_date="20200101",
                adjust="qfq",
                auto_fetch=True,
                progress_cb=lambda m: self.progress.emit(m),
            )
            if df is None or df.empty:
                self.error.emit(f"无法获取 {self.code} 数据")
                return

            self.progress.emit("正在检测信号…")
            params = DEFAULT_PARAMS.get(self.strategy_type, {})
            cfg = StrategyConfig(
                name=STRATEGY_REGISTRY[self.strategy_type][0],
                strategy_type=self.strategy_type,
                params=params,
            )
            strategy = build_strategy(cfg)

            account = get_account()
            position = account.get_position(self.code)
            signal, reason = check_latest_signal(strategy, df, position)

            last_price = float(df["close"].iloc[-1])
            order = None

            if signal == 1 and position is None:
                self.progress.emit(f"检测到买入信号，正在模拟下单…")
                order = account.place_buy(
                    self.code, last_price,
                    self.commission, self.slippage,
                    strategy=cfg.name,
                    signal_reason=reason,
                )
            elif signal == -1 and position is not None:
                self.progress.emit(f"检测到卖出信号，正在模拟卖出…")
                order = account.place_sell(
                    self.code, last_price,
                    self.commission, self.slippage,
                    strategy=cfg.name,
                    signal_reason=reason,
                )

            self.result.emit(signal, reason, order)
        except Exception as e:
            self.error.emit(str(e))


class PaperTradingPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._current_df: pd.DataFrame = pd.DataFrame()
        self._current_code: str = ""
        self._init_ui()
        self._refresh_account()
        self._refresh_positions()
        self._refresh_orders()

    # ── UI 初始化 ─────────────────────────────────────────────────────────────

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setSpacing(8)
        main_layout.setContentsMargins(8, 8, 8, 8)

        # 账户概览
        main_layout.addWidget(self._build_account_group())

        # 执行区
        main_layout.addWidget(self._build_execute_group())

        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setTextVisible(False)
        main_layout.addWidget(self.progress_bar)

        # 持仓 + 委托拆分视图
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_positions_group())
        splitter.addWidget(self._build_orders_group())
        splitter.setSizes([420, 680])
        main_layout.addWidget(splitter, 1)

    def _build_account_group(self) -> QGroupBox:
        grp = QGroupBox("账户概览")
        layout = QHBoxLayout(grp)

        self.lbl_total = QLabel("总资产: --")
        self.lbl_balance = QLabel("可用资金: --")
        self.lbl_mv = QLabel("持仓市值: --")
        self.lbl_pnl = QLabel("总盈亏: --")

        for lbl in (self.lbl_total, self.lbl_balance, self.lbl_mv, self.lbl_pnl):
            lbl.setStyleSheet("font-size: 13px; font-weight: bold; padding: 0 10px;")
            layout.addWidget(lbl)

        layout.addStretch()
        btn_reset = QPushButton("重置账户")
        btn_reset.setStyleSheet("color: #f38ba8;")
        btn_reset.clicked.connect(self._on_reset_account)
        layout.addWidget(btn_reset)
        return grp

    def _build_execute_group(self) -> QGroupBox:
        grp = QGroupBox("执行区")
        layout = QVBoxLayout(grp)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("股票代码:"))
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("如 06809")
        self.code_input.setMaximumWidth(100)
        row1.addWidget(self.code_input)

        row1.addWidget(QLabel("策略:"))
        self.strategy_combo = QComboBox()
        for key, (name, _) in STRATEGY_REGISTRY.items():
            self.strategy_combo.addItem(name, userData=key)
        row1.addWidget(self.strategy_combo)

        row1.addWidget(QLabel("手续费:"))
        self.commission_spin = QDoubleSpinBox()
        self.commission_spin.setRange(0, 0.01)
        self.commission_spin.setDecimals(4)
        self.commission_spin.setSingleStep(0.0001)
        self.commission_spin.setValue(DEFAULT_COMMISSION)
        self.commission_spin.setMaximumWidth(90)
        row1.addWidget(self.commission_spin)

        row1.addWidget(QLabel("滑点:"))
        self.slippage_spin = QDoubleSpinBox()
        self.slippage_spin.setRange(0, 0.05)
        self.slippage_spin.setDecimals(4)
        self.slippage_spin.setSingleStep(0.001)
        self.slippage_spin.setValue(DEFAULT_SLIPPAGE)
        self.slippage_spin.setMaximumWidth(90)
        row1.addWidget(self.slippage_spin)

        row1.addWidget(QLabel("初始资金:"))
        self.initial_spin = QDoubleSpinBox()
        self.initial_spin.setRange(10_000, 10_000_000)
        self.initial_spin.setDecimals(0)
        self.initial_spin.setSingleStep(10_000)
        self.initial_spin.setValue(100_000)
        self.initial_spin.setMaximumWidth(110)
        row1.addWidget(self.initial_spin)

        row1.addStretch()
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.btn_check = QPushButton("  检测信号 & 执行  ")
        self.btn_check.setStyleSheet(
            "QPushButton { background: #313244; color: #cdd6f4; "
            "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
            "QPushButton:hover { background: #45475a; }"
        )
        self.btn_check.clicked.connect(self._on_check_signal)
        row2.addWidget(self.btn_check)

        btn_refresh = QPushButton("刷新持仓")
        btn_refresh.clicked.connect(self._on_refresh_all)
        row2.addWidget(btn_refresh)
        row2.addStretch()

        self.signal_label = QLabel("●  等待检测")
        self.signal_label.setStyleSheet("color: #6c7086; font-size: 12px; padding-left: 10px;")
        row2.addWidget(self.signal_label)

        layout.addLayout(row2)
        return grp

    def _build_positions_group(self) -> QGroupBox:
        grp = QGroupBox("当前持仓")
        layout = QVBoxLayout(grp)
        self.pos_table = QTableWidget()
        self.pos_table.setColumnCount(6)
        self.pos_table.setHorizontalHeaderLabels(["代码", "股数", "均价", "现价", "市值", "盈亏%"])
        self.pos_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.pos_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pos_table.setAlternatingRowColors(True)
        self.pos_table.setStyleSheet(
            "QTableWidget { alternate-background-color: #252535; }"
        )
        self.pos_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.pos_table)
        return grp

    def _build_orders_group(self) -> QGroupBox:
        grp = QGroupBox("最近委托记录（最近100条）")
        layout = QVBoxLayout(grp)
        self.orders_table = QTableWidget()
        self.orders_table.setColumnCount(8)
        self.orders_table.setHorizontalHeaderLabels(
            ["时间", "代码", "方向", "股数", "成交价", "手续费", "策略", "信号原因"]
        )
        self.orders_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.orders_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.orders_table.setAlternatingRowColors(True)
        self.orders_table.setStyleSheet(
            "QTableWidget { alternate-background-color: #252535; }"
        )
        self.orders_table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.orders_table)
        return grp

    # ── 刷新 UI ───────────────────────────────────────────────────────────────

    def _refresh_account(self):
        account = get_account()
        # 用最新价格计算总资产（持仓用均价估算）
        prices = {
            code: pos["avg_price"]
            for code, pos in account.all_positions().items()
        }
        total = account.get_total_asset(prices)
        pnl = total - account.initial
        pnl_pct = pnl / account.initial * 100 if account.initial else 0
        mv = total - account.balance

        self.lbl_total.setText(f"总资产: {total:,.0f}")
        self.lbl_balance.setText(f"可用资金: {account.balance:,.0f}")
        self.lbl_mv.setText(f"持仓市值: {mv:,.0f}")

        pnl_color = "#f38ba8" if pnl < 0 else "#a6e3a1"
        sign = "+" if pnl >= 0 else ""
        self.lbl_pnl.setText(f"总盈亏: {sign}{pnl:,.0f}（{sign}{pnl_pct:.2f}%）")
        self.lbl_pnl.setStyleSheet(
            f"font-size: 13px; font-weight: bold; padding: 0 10px; color: {pnl_color};"
        )

    def _refresh_positions(self):
        account = get_account()
        positions = account.all_positions()
        self.pos_table.setRowCount(len(positions))
        for i, (code, pos) in enumerate(positions.items()):
            avg = pos["avg_price"]
            shares = pos["shares"]
            # 现价：用最后已知收盘价（若有 df 则取最新，否则用均价）
            current_price = avg
            if hasattr(self, "_price_cache") and code in self._price_cache:
                current_price = self._price_cache[code]

            mv = current_price * shares
            pnl_pct = (current_price - avg) / avg * 100 if avg else 0

            items = [
                (code, None),
                (str(shares), None),
                (f"{avg:.3f}", None),
                (f"{current_price:.3f}", None),
                (f"{mv:,.0f}", None),
                (f"{pnl_pct:+.2f}%", "#f38ba8" if pnl_pct < 0 else "#a6e3a1"),
            ]
            for j, (text, color) in enumerate(items):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if color:
                    item.setForeground(QColor(color))
                self.pos_table.setItem(i, j, item)
        self.pos_table.resizeColumnsToContents()

    def _refresh_orders(self):
        from app.data.storage import load_paper_orders
        df = load_paper_orders(100)
        self.orders_table.setRowCount(len(df))
        for i, row in df.iterrows():
            direction = str(row.get("direction", ""))
            dir_text = "买入" if direction == "buy" else "卖出"
            dir_color = "#a6e3a1" if direction == "buy" else "#f38ba8"

            cells = [
                (str(row.get("fill_time", ""))[:16], None),
                (str(row.get("code", "")), None),
                (dir_text, dir_color),
                (str(row.get("shares", "")), None),
                (f"{float(row.get('fill_price', 0)):.3f}", None),
                (f"{float(row.get('commission', 0)):.2f}", None),
                (str(row.get("strategy", "")), None),
                (str(row.get("signal_reason", "")), None),
            ]
            for j, (text, color) in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                if color:
                    item.setForeground(QColor(color))
                self.orders_table.setItem(i, j, item)
        self.orders_table.resizeColumnsToContents()

    # ── 事件处理 ──────────────────────────────────────────────────────────────

    def _on_check_signal(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.warning(self, "提示", "请输入股票代码")
            return

        strategy_type = self.strategy_combo.currentData()
        commission = self.commission_spin.value()
        slippage = self.slippage_spin.value()

        self.btn_check.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.signal_label.setText("●  检测中…")
        self.signal_label.setStyleSheet("color: #f9e2af; font-size: 12px; padding-left: 10px;")

        self._worker = SignalCheckWorker(code, strategy_type, commission, slippage)
        self._worker.progress.connect(self._on_progress)
        self._worker.result.connect(self._on_signal_result)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, msg: str):
        self.signal_label.setText(f"●  {msg}")

    def _on_signal_result(self, signal: int, reason: str, order):
        self.btn_check.setEnabled(True)
        self.progress_bar.setVisible(False)

        if signal == 1:
            color = "#a6e3a1"
            prefix = "● 买入信号"
        elif signal == -1:
            color = "#f38ba8"
            prefix = "● 卖出信号"
        else:
            color = "#6c7086"
            prefix = "● 无信号"

        self.signal_label.setText(f"{prefix}：{reason}")
        self.signal_label.setStyleSheet(
            f"color: {color}; font-size: 12px; padding-left: 10px;"
        )

        # 更新价格缓存（如果 worker 有数据，这里通过重新拉取来获取现价）
        code = self.code_input.text().strip()
        if signal != 0 and order is not None:
            if not hasattr(self, "_price_cache"):
                self._price_cache = {}
            self._price_cache[code] = order.fill_price

        self._refresh_account()
        self._refresh_positions()
        self._refresh_orders()

    def _on_error(self, msg: str):
        self.btn_check.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.signal_label.setText(f"● 错误: {msg}")
        self.signal_label.setStyleSheet("color: #f38ba8; font-size: 12px; padding-left: 10px;")
        QMessageBox.critical(self, "错误", msg)

    def _on_refresh_all(self):
        self._refresh_account()
        self._refresh_positions()
        self._refresh_orders()

    def _on_reset_account(self):
        reply = QMessageBox.question(
            self, "确认重置",
            "确定要重置模拟账户吗？\n所有持仓和委托记录将被清空，账户恢复到初始资金。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        initial = self.initial_spin.value()
        account = get_account()
        account.reset(initial)

        # 清除委托记录
        from app.config import DB_PATH
        import sqlite3
        conn = sqlite3.connect(DB_PATH)
        conn.execute("DELETE FROM paper_orders")
        conn.commit()
        conn.close()

        if hasattr(self, "_price_cache"):
            self._price_cache.clear()

        self._refresh_account()
        self._refresh_positions()
        self._refresh_orders()
        self.signal_label.setText("●  账户已重置")
        self.signal_label.setStyleSheet("color: #a6e3a1; font-size: 12px; padding-left: 10px;")

    def on_strategy_received(self, cfg, df: pd.DataFrame):
        """由主窗口 strategy_ready 信号触发，自动填写代码和策略"""
        if df is not None and not df.empty and "code" in df.columns:
            code = df["code"].iloc[0]
            self.code_input.setText(str(code))
            self._current_code = str(code)

            # 更新价格缓存
            if not hasattr(self, "_price_cache"):
                self._price_cache = {}
            self._price_cache[str(code)] = float(df["close"].iloc[-1])

        # 选择对应策略
        for i in range(self.strategy_combo.count()):
            if self.strategy_combo.itemData(i) == cfg.strategy_type:
                self.strategy_combo.setCurrentIndex(i)
                break

        self._refresh_positions()
