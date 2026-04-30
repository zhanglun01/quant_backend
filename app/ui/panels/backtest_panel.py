"""回测结果面板"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QTableWidget, QTableWidgetItem, QSplitter,
    QTextEdit, QDoubleSpinBox, QFormLayout, QPushButton,
    QTabWidget, QProgressBar, QMessageBox,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont
import pandas as pd

from app.core.strategy import StrategyConfig, build_strategy
from app.core.backtest import run_backtest, BacktestResult
from app.config import DEFAULT_INITIAL_CAPITAL, DEFAULT_COMMISSION, DEFAULT_SLIPPAGE
from app.ui.widgets.chart_canvas import EquityChartWidget


class BacktestWorker(QThread):
    finished = Signal(object)
    error = Signal(str)

    def __init__(self, cfg, df, capital, commission, slippage):
        super().__init__()
        self.cfg = cfg
        self.df = df
        self.capital = capital
        self.commission = commission
        self.slippage = slippage

    def run(self):
        try:
            strategy = build_strategy(self.cfg)
            result = run_backtest(
                strategy, self.df,
                initial_capital=self.capital,
                commission=self.commission,
                slippage=self.slippage,
            )
            self.finished.emit(result)
        except Exception as e:
            import traceback
            self.error.emit(traceback.format_exc())


class BacktestPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._cfg: StrategyConfig = None
        self._df: pd.DataFrame = pd.DataFrame()
        self._result: BacktestResult = None
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # 顶部参数栏
        top = QGroupBox("回测参数")
        top_form = QHBoxLayout(top)

        form = QFormLayout()
        self.capital_spin = QDoubleSpinBox()
        self.capital_spin.setRange(10000, 10_000_000)
        self.capital_spin.setSingleStep(10000)
        self.capital_spin.setValue(DEFAULT_INITIAL_CAPITAL)
        self.capital_spin.setPrefix("¥ ")
        form.addRow("初始资金:", self.capital_spin)

        self.commission_spin = QDoubleSpinBox()
        self.commission_spin.setRange(0, 0.01)
        self.commission_spin.setSingleStep(0.0001)
        self.commission_spin.setDecimals(4)
        self.commission_spin.setValue(DEFAULT_COMMISSION)
        form.addRow("手续费率:", self.commission_spin)

        self.slippage_spin = QDoubleSpinBox()
        self.slippage_spin.setRange(0, 0.01)
        self.slippage_spin.setSingleStep(0.0001)
        self.slippage_spin.setDecimals(4)
        self.slippage_spin.setValue(DEFAULT_SLIPPAGE)
        form.addRow("滑点:", self.slippage_spin)

        top_form.addLayout(form)

        btn_col = QVBoxLayout()
        self.btn_run = QPushButton("▶  开始回测")
        self.btn_run.setMinimumHeight(40)
        self.btn_run.clicked.connect(self._run_backtest)
        btn_col.addWidget(self.btn_run)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        btn_col.addWidget(self.progress)
        btn_col.addStretch()
        top_form.addLayout(btn_col)

        self.info_label = QLabel("未加载策略，请先在「策略配置」中设置策略并点击「前往回测」")
        self.info_label.setStyleSheet("color: #f9e2af; padding: 4px; font-size: 11px;")
        top_form.addWidget(self.info_label)

        layout.addWidget(top)

        # 主体：统计卡片 + 图表 + 交易记录
        splitter = QSplitter(Qt.Orientation.Vertical)

        # ── 统计指标 ────────────────────────────────
        stats_widget = QWidget()
        stats_layout = QHBoxLayout(stats_widget)
        stats_layout.setSpacing(8)
        self._stat_labels = {}
        metrics = [
            ("total_return", "总收益率"),
            ("annualized_return", "年化收益"),
            ("max_drawdown", "最大回撤"),
            ("sharpe_ratio", "夏普比率"),
            ("win_rate", "胜率"),
            ("profit_factor", "盈亏比"),
            ("total_trades", "交易次数"),
            ("avg_hold_days", "均持仓天"),
        ]
        for key, name in metrics:
            card = self._make_stat_card(name, "--")
            self._stat_labels[key] = card[1]
            stats_layout.addWidget(card[0])
        splitter.addWidget(stats_widget)

        # ── 图表 + 交易记录 ───────────────────────────
        bottom_tabs = QTabWidget()

        self.equity_chart = EquityChartWidget()
        bottom_tabs.addTab(self.equity_chart, "资金曲线")

        self.trade_table = QTableWidget()
        self.trade_table.setColumnCount(7)
        self.trade_table.setHorizontalHeaderLabels(
            ["买入日期", "卖出日期", "买入价", "卖出价", "股数", "盈亏(元)", "盈亏%"]
        )
        self.trade_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.trade_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.trade_table.horizontalHeader().setStretchLastSection(True)
        bottom_tabs.addTab(self.trade_table, "交易明细")

        self.report_text = QTextEdit()
        self.report_text.setReadOnly(True)
        self.report_text.setFont(QFont("Courier New", 10))
        bottom_tabs.addTab(self.report_text, "回测报告")

        splitter.addWidget(bottom_tabs)
        splitter.setSizes([120, 600])
        layout.addWidget(splitter)

    def _make_stat_card(self, title: str, value: str):
        card = QGroupBox(title)
        card.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout = QVBoxLayout(card)
        val_label = QLabel(value)
        val_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        val_label.setFont(QFont("Courier New", 14, QFont.Weight.Bold))
        card_layout.addWidget(val_label)
        return card, val_label

    def receive_strategy(self, cfg: StrategyConfig, df: pd.DataFrame):
        """主窗口注入策略和数据"""
        self.load_strategy(cfg, df)

    def load_strategy(self, cfg: StrategyConfig, df: pd.DataFrame):
        self._cfg = cfg
        self._df = df
        code = df["code"].iloc[0] if "code" in df.columns and not df.empty else ""
        start = str(df["date"].min())[:10] if not df.empty else ""
        end = str(df["date"].max())[:10] if not df.empty else ""
        self.info_label.setText(
            f"策略：{cfg.name}  |  代码：{code}  |  数据：{start} ~ {end}（{len(df)} 条）"
        )

    def _run_backtest(self):
        if self._cfg is None or self._df.empty:
            QMessageBox.information(self, "提示", "请先在「策略配置」中完成策略配置并点击「前往回测」")
            return
        self.btn_run.setEnabled(False)
        self.progress.setVisible(True)
        self._worker = BacktestWorker(
            self._cfg, self._df,
            self.capital_spin.value(),
            self.commission_spin.value(),
            self.slippage_spin.value(),
        )
        self._worker.finished.connect(self._on_result)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_result(self, result: BacktestResult):
        self.btn_run.setEnabled(True)
        self.progress.setVisible(False)
        self._result = result
        self._update_stats(result)
        self._update_trades(result)
        self._update_chart(result)
        self._generate_report(result)

    def _on_error(self, msg: str):
        self.btn_run.setEnabled(True)
        self.progress.setVisible(False)
        QMessageBox.critical(self, "回测错误", msg)

    def _pct_fmt(self, v: float) -> str:
        return f"{v * 100:+.2f}%"

    def _update_stats(self, r: BacktestResult):
        def colored(label, val_str, positive_good=True):
            label.setText(val_str)
            try:
                num = float(val_str.replace("%", "").replace("+", ""))
                if positive_good:
                    color = "#a6e3a1" if num > 0 else "#f38ba8"
                else:
                    color = "#f38ba8" if num > 0 else "#a6e3a1"
            except ValueError:
                color = "#cdd6f4"
            label.setStyleSheet(f"color: {color};")

        colored(self._stat_labels["total_return"], self._pct_fmt(r.total_return))
        colored(self._stat_labels["annualized_return"], self._pct_fmt(r.annualized_return))
        colored(self._stat_labels["max_drawdown"], f"{r.max_drawdown * 100:.2f}%", positive_good=False)
        self._stat_labels["sharpe_ratio"].setText(f"{r.sharpe_ratio:.3f}")
        self._stat_labels["win_rate"].setText(f"{r.win_rate * 100:.1f}%")
        self._stat_labels["profit_factor"].setText(f"{r.profit_factor:.2f}")
        self._stat_labels["total_trades"].setText(str(r.total_trades))
        self._stat_labels["avg_hold_days"].setText(f"{r.avg_hold_days:.1f}")

    def _update_trades(self, r: BacktestResult):
        self.trade_table.setRowCount(len(r.trades))
        for i, t in enumerate(r.trades):
            items = [
                t.entry_date, t.exit_date,
                f"{t.entry_price:.3f}", f"{t.exit_price:.3f}",
                str(t.shares),
                f"{t.pnl:+.2f}",
                f"{t.pnl_pct * 100:+.2f}%",
            ]
            for j, text in enumerate(items):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if j >= 5:
                    color = "#a6e3a1" if t.pnl > 0 else "#f38ba8"
                    item.setForeground(QColor(color))
                self.trade_table.setItem(i, j, item)
        self.trade_table.resizeColumnsToContents()

    def _update_chart(self, r: BacktestResult):
        if not r.equity_curve.empty:
            self.equity_chart.plot(
                r.equity_curve, r.benchmark_curve,
                trades=r.trades,
                initial_capital=r.initial_capital,
            )

    def _generate_report(self, r: BacktestResult):
        lines = [
            "=" * 52,
            f"  回测报告  —  {self._cfg.name if self._cfg else ''}",
            "=" * 52,
            f"  策略类型     : {self._cfg.strategy_type if self._cfg else ''}",
            f"  回测区间     : {str(self._df['date'].min())[:10] if not self._df.empty else '--'}"
            f" ~ {str(self._df['date'].max())[:10] if not self._df.empty else '--'}",
            f"  初始资金     : ¥{r.initial_capital:,.0f}",
            f"  最终资金     : ¥{r.final_capital:,.0f}",
            "-" * 52,
            f"  总收益率     : {r.total_return * 100:+.2f}%",
            f"  年化收益率   : {r.annualized_return * 100:+.2f}%",
            f"  最大回撤     : {r.max_drawdown * 100:.2f}%",
            f"  夏普比率     : {r.sharpe_ratio:.3f}",
            "-" * 52,
            f"  总交易次数   : {r.total_trades}",
            f"  盈利次数     : {r.winning_trades}",
            f"  亏损次数     : {r.losing_trades}",
            f"  胜率         : {r.win_rate * 100:.1f}%",
            f"  盈亏比       : {r.profit_factor:.2f}",
            f"  平均持仓天数 : {r.avg_hold_days:.1f} 天",
            "=" * 52,
            "  ⚠️  本报告仅供个人学习参考，不构成投资建议",
            "=" * 52,
        ]
        self.report_text.setPlainText("\n".join(lines))
