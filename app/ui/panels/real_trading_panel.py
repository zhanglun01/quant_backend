"""真实交易面板（第⑥ Tab）"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QComboBox,
    QTableWidget, QTableWidgetItem, QProgressBar,
    QMessageBox, QDoubleSpinBox, QSpinBox,
    QTextEdit,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor

import pandas as pd

from app.config import DEFAULT_COMMISSION, DEFAULT_SLIPPAGE
from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
from app.core.paper_trader import check_latest_signal
from app.core.real_trader import OrderRequest, RealTrader, TradeNotifier
from app.data import manager, storage


class RealSignalWorker(QThread):
    """后台线程：拉取数据 → 检测信号（不下单，仅返回信号结果）"""
    progress = Signal(str)
    result = Signal(int, str, float)   # signal, reason, last_price
    error = Signal(str)

    def __init__(self, code: str, strategy_type: str):
        super().__init__()
        self.code = code
        self.strategy_type = strategy_type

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
            signal, reason = check_latest_signal(strategy, df, position=None)
            last_price = float(df["close"].iloc[-1])
            self.result.emit(signal, reason, last_price)
        except Exception as e:
            self.error.emit(str(e))


class RealTradingPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._worker = None
        self._trader = RealTrader()
        self._notifier = TradeNotifier()
        self._current_signal: int = 0
        self._current_reason: str = ""
        self._current_price: float = 0.0
        self._current_code: str = ""
        self._validation_result = None
        self._current_req = None
        self._init_ui()
        self._refresh_orders()

    # ── UI 初始化 ─────────────────────────────────────────────────────────────

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(8, 8, 8, 8)

        layout.addWidget(self._build_signal_group())
        layout.addWidget(self._build_orders_group())
        layout.addWidget(self._build_log_group())

    def _build_signal_group(self) -> QGroupBox:
        grp = QGroupBox("信号检测与下单")
        outer = QVBoxLayout(grp)

        # 行1：代码 / 策略 / 手续费 / 滑点
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("代码:"))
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

        row1.addStretch()
        outer.addLayout(row1)

        # 行2：风控参数
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("单笔上限CNY:"))
        self.max_cny_spin = QSpinBox()
        self.max_cny_spin.setRange(1000, 10_000_000)
        self.max_cny_spin.setSingleStep(5000)
        self.max_cny_spin.setValue(50_000)
        self.max_cny_spin.setMaximumWidth(120)
        row2.addWidget(self.max_cny_spin)

        row2.addWidget(QLabel("单笔上限HKD:"))
        self.max_hkd_spin = QSpinBox()
        self.max_hkd_spin.setRange(1000, 10_000_000)
        self.max_hkd_spin.setSingleStep(5000)
        self.max_hkd_spin.setValue(50_000)
        self.max_hkd_spin.setMaximumWidth(120)
        row2.addWidget(self.max_hkd_spin)

        row2.addWidget(QLabel("每日次数:"))
        self.max_daily_spin = QSpinBox()
        self.max_daily_spin.setRange(1, 20)
        self.max_daily_spin.setValue(3)
        self.max_daily_spin.setMaximumWidth(60)
        row2.addWidget(self.max_daily_spin)

        row2.addStretch()
        outer.addLayout(row2)

        # 行3：检测按钮 + 进度条 + 信号结果 + 下单按钮
        row3 = QHBoxLayout()
        self.btn_detect = QPushButton("  检测信号  ")
        self.btn_detect.setStyleSheet(
            "QPushButton { background: #313244; color: #cdd6f4; "
            "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
            "QPushButton:hover { background: #45475a; }"
        )
        self.btn_detect.clicked.connect(self._on_detect_signal)
        row3.addWidget(self.btn_detect)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.progress_bar.setFixedHeight(5)
        self.progress_bar.setTextVisible(False)
        row3.addWidget(self.progress_bar)

        self.signal_label = QLabel("●  等待检测")
        self.signal_label.setStyleSheet("color: #6c7086; font-size: 12px; padding: 0 10px;")
        row3.addWidget(self.signal_label, 1)

        self.btn_order = QPushButton("⚠️  确认下单")
        self.btn_order.setEnabled(False)
        self.btn_order.setStyleSheet(
            "QPushButton { background: #313244; color: #6c7086; "
            "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
        )
        self.btn_order.clicked.connect(self._on_confirm_order)
        row3.addWidget(self.btn_order)

        outer.addLayout(row3)
        return grp

    def _build_orders_group(self) -> QGroupBox:
        grp = QGroupBox("今日操作记录")
        layout = QVBoxLayout(grp)
        self.orders_table = QTableWidget()
        self.orders_table.setColumnCount(7)
        self.orders_table.setHorizontalHeaderLabels(
            ["时间", "代码", "方向", "数量", "参考价", "策略", "状态"]
        )
        self.orders_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.orders_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.orders_table.setAlternatingRowColors(True)
        self.orders_table.setStyleSheet(
            "QTableWidget { alternate-background-color: #252535; }"
        )
        self.orders_table.horizontalHeader().setStretchLastSection(True)
        self.orders_table.setMaximumHeight(180)
        layout.addWidget(self.orders_table)
        return grp

    def _build_log_group(self) -> QGroupBox:
        grp = QGroupBox("操作日志")
        layout = QVBoxLayout(grp)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(140)
        self.log_text.setStyleSheet(
            "QTextEdit { background: #181825; color: #6c7086; "
            "font-size: 11px; font-family: monospace; }"
        )
        layout.addWidget(self.log_text)
        return grp

    # ── 刷新 ─────────────────────────────────────────────────────────────────

    def _refresh_orders(self):
        from datetime import datetime
        today = datetime.now().strftime("%Y-%m-%d")
        df = storage.load_real_orders(100)
        if not df.empty:
            df = df[df["create_time"].str.startswith(today)]
        self.orders_table.setRowCount(len(df))
        for i, row in df.iterrows():
            direction = str(row.get("direction", ""))
            dir_text = "买入" if direction == "buy" else "卖出"
            dir_color = "#a6e3a1" if direction == "buy" else "#f38ba8"
            cells = [
                (str(row.get("create_time", ""))[:16], None),
                (str(row.get("code", "")), None),
                (dir_text, dir_color),
                (str(row.get("shares", "")), None),
                (f"{float(row.get('ref_price', 0)):.2f}", None),
                (str(row.get("strategy", "")), None),
                (str(row.get("status", "")), None),
            ]
            for j, (text, color) in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                if color:
                    item.setForeground(QColor(color))
                self.orders_table.setItem(i, j, item)
        self.orders_table.resizeColumnsToContents()

    def _append_log(self, text: str):
        self.log_text.append(text)
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    # ── 事件处理 ──────────────────────────────────────────────────────────────

    def _on_detect_signal(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.warning(self, "提示", "请输入股票代码")
            return

        self._current_code = code
        strategy_type = self.strategy_combo.currentData()

        self.btn_detect.setEnabled(False)
        self.btn_order.setEnabled(False)
        self.btn_order.setStyleSheet(
            "QPushButton { background: #313244; color: #6c7086; "
            "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
        )
        self.progress_bar.setVisible(True)
        self.signal_label.setText("●  检测中…")
        self.signal_label.setStyleSheet("color: #f9e2af; font-size: 12px; padding: 0 10px;")

        self._worker = RealSignalWorker(code, strategy_type)
        self._worker.progress.connect(lambda m: self.signal_label.setText(f"●  {m}"))
        self._worker.result.connect(self._on_signal_result)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_signal_result(self, signal: int, reason: str, last_price: float):
        self.btn_detect.setEnabled(True)
        self.progress_bar.setVisible(False)

        self._current_signal = signal
        self._current_reason = reason
        self._current_price = last_price

        if signal == 0:
            self.signal_label.setText(f"●  无信号：{reason}")
            self.signal_label.setStyleSheet("color: #6c7086; font-size: 12px; padding: 0 10px;")
            self._validation_result = None
            return

        # 有信号 → 风控校验
        code = self._current_code
        market = "HK" if (len(code) == 5 and code.isdigit()) else "A"
        direction = "buy" if signal == 1 else "sell"

        req = OrderRequest(
            code=code,
            direction=direction,
            last_price=last_price,
            strategy=self.strategy_combo.currentText(),
            signal_reason=reason,
            market=market,
        )

        vr = self._trader.validate_order(
            req,
            max_amount_cny=self.max_cny_spin.value(),
            max_amount_hkd=self.max_hkd_spin.value(),
            max_daily=self.max_daily_spin.value(),
        )
        self._validation_result = vr
        self._current_req = req

        signal_prefix = "● 买入信号" if signal == 1 else "● 卖出信号"
        signal_color = "#a6e3a1" if signal == 1 else "#f38ba8"

        if not vr.passed:
            self.signal_label.setText(f"{signal_prefix}：{reason}  ❌ {vr.reason}")
            self.signal_label.setStyleSheet("color: #f38ba8; font-size: 12px; padding: 0 10px;")
            self.btn_order.setEnabled(False)
            self.btn_order.setStyleSheet(
                "QPushButton { background: #45202a; color: #f38ba8; "
                "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
            )
            short_reason = vr.reason[:20] + "…" if len(vr.reason) > 20 else vr.reason
            self.btn_order.setText(f"❌  {short_reason}")
        else:
            warning_suffix = f"  {vr.warning}" if vr.warning else ""
            self.signal_label.setText(f"{signal_prefix}：{reason}{warning_suffix}")
            self.signal_label.setStyleSheet(
                f"color: {signal_color}; font-size: 12px; padding: 0 10px;"
            )
            self.btn_order.setEnabled(True)
            btn_style_base = (
                "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px;"
            )
            if vr.warning:
                self.btn_order.setStyleSheet(
                    f"QPushButton {{ background: #f9e2af; color: #1e1e2e; {btn_style_base} }}"
                    f"QPushButton:hover {{ background: #e8d09e; }}"
                )
            else:
                self.btn_order.setStyleSheet(
                    f"QPushButton {{ background: #a6e3a1; color: #1e1e2e; {btn_style_base} }}"
                    f"QPushButton:hover {{ background: #94d3a0; }}"
                )
            self.btn_order.setText("⚠️  确认下单")

    def _on_confirm_order(self):
        if not self._validation_result or not self._validation_result.passed:
            return

        from app.ui.dialogs.trade_confirm_dialog import TradeConfirmDialog
        dlg = TradeConfirmDialog(self._current_req, self._validation_result, parent=self)
        if dlg.exec() != TradeConfirmDialog.DialogCode.Accepted:
            return

        log = self._notifier.notify_and_open(
            self._current_req,
            self._validation_result.shares,
            self._validation_result.est_amount,
        )
        self._trader.record_order(
            self._current_req,
            self._validation_result.shares,
            self._validation_result.est_amount,
        )

        self._append_log(log)
        self._refresh_orders()

        self.btn_order.setEnabled(False)
        self.btn_order.setStyleSheet(
            "QPushButton { background: #313244; color: #6c7086; "
            "font-size: 13px; font-weight: bold; border-radius: 4px; padding: 6px 16px; }"
        )
        self.btn_order.setText("⚠️  确认下单")

    def _on_error(self, msg: str):
        self.btn_detect.setEnabled(True)
        self.progress_bar.setVisible(False)
        self.signal_label.setText(f"● 错误: {msg}")
        self.signal_label.setStyleSheet("color: #f38ba8; font-size: 12px; padding: 0 10px;")
        QMessageBox.critical(self, "错误", msg)

    def on_strategy_received(self, cfg, df: pd.DataFrame):
        """由主窗口 strategy_ready 信号触发，自动填写代码和策略"""
        if df is not None and not df.empty and "code" in df.columns:
            code = str(df["code"].iloc[0])
            self.code_input.setText(code)
            self._current_code = code

        for i in range(self.strategy_combo.count()):
            if self.strategy_combo.itemData(i) == cfg.strategy_type:
                self.strategy_combo.setCurrentIndex(i)
                break
