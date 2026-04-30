"""策略配置面板 + K 线预览"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QComboBox,
    QDoubleSpinBox, QSpinBox, QCheckBox,
    QFormLayout, QSplitter, QScrollArea, QTabWidget,
    QMessageBox, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal

import pandas as pd

from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
from app.core.indicators import add_all_indicators
from app.ui.widgets.chart_canvas import KLineWidget, IndicatorChartWidget


class StrategyPanel(QWidget):
    strategy_ready = Signal(object, pd.DataFrame)  # (StrategyConfig, df)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._df: pd.DataFrame = pd.DataFrame()
        self._current_code: str = ""
        self._init_ui()

    def _init_ui(self):
        layout = QHBoxLayout(self)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter)

        # ── 左：参数配置 ─────────────────────────────
        left = QWidget()
        left.setMaximumWidth(340)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(10)

        grp_basic = QGroupBox("基础设置")
        form_basic = QFormLayout(grp_basic)

        self.strategy_name = QLineEdit("我的策略")
        form_basic.addRow("策略名称:", self.strategy_name)

        self.strategy_type = QComboBox()
        for key, (label, _) in STRATEGY_REGISTRY.items():
            self.strategy_type.addItem(label, key)
        self.strategy_type.currentIndexChanged.connect(self._on_strategy_changed)
        form_basic.addRow("策略类型:", self.strategy_type)

        left_layout.addWidget(grp_basic)

        # 策略参数动态区域
        self.grp_params = QGroupBox("策略参数")
        self.params_layout = QFormLayout(self.grp_params)
        left_layout.addWidget(self.grp_params)

        # 风控参数
        grp_risk = QGroupBox("风险控制")
        form_risk = QFormLayout(grp_risk)

        self.stop_loss = QDoubleSpinBox()
        self.stop_loss.setRange(0, 0.5)
        self.stop_loss.setSingleStep(0.01)
        self.stop_loss.setValue(0.05)
        self.stop_loss.setSuffix("  (0=不启用)")
        form_risk.addRow("止损比例:", self.stop_loss)

        self.take_profit = QDoubleSpinBox()
        self.take_profit.setRange(0, 2.0)
        self.take_profit.setSingleStep(0.05)
        self.take_profit.setValue(0.15)
        self.take_profit.setSuffix("  (0=不启用)")
        form_risk.addRow("止盈比例:", self.take_profit)

        self.max_hold_days = QSpinBox()
        self.max_hold_days.setRange(0, 365)
        self.max_hold_days.setValue(0)
        self.max_hold_days.setSuffix(" 天 (0=不限)")
        form_risk.addRow("最大持仓天数:", self.max_hold_days)

        left_layout.addWidget(grp_risk)

        # 操作按钮
        btn_layout = QVBoxLayout()
        self.btn_preview = QPushButton("预览 K 线 & 信号")
        self.btn_preview.clicked.connect(self._preview_chart)
        self.btn_go_backtest = QPushButton("前往回测 →")
        self.btn_go_backtest.clicked.connect(self._emit_strategy)
        btn_layout.addWidget(self.btn_preview)
        btn_layout.addWidget(self.btn_go_backtest)
        left_layout.addLayout(btn_layout)
        left_layout.addStretch()

        splitter.addWidget(left)

        # ── 右：图表预览 ──────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setSpacing(4)

        self.data_label = QLabel("未加载数据 —— 请先在「数据管理」中获取数据")
        self.data_label.setStyleSheet("color: #6c7086; font-size: 11px; padding: 4px;")
        right_layout.addWidget(self.data_label)

        chart_tabs = QTabWidget()
        self.kline_widget = KLineWidget()
        self.indicator_widget = IndicatorChartWidget()
        chart_tabs.addTab(self.kline_widget, "K 线 & 均线")
        chart_tabs.addTab(self.indicator_widget, "技术指标")
        right_layout.addWidget(chart_tabs)

        splitter.addWidget(right)
        splitter.setSizes([340, 760])

        # 初始化参数区
        self._on_strategy_changed(0)

    def _on_strategy_changed(self, _index):
        """根据策略类型刷新参数表单"""
        # 清空旧参数
        while self.params_layout.rowCount() > 0:
            self.params_layout.removeRow(0)

        key = self.strategy_type.currentData()
        self._param_widgets = {}
        defaults = DEFAULT_PARAMS.get(key, {})

        for param_name, default_val in defaults.items():
            label = param_name.replace("_", " ").title() + ":"
            if isinstance(default_val, bool):
                widget = QCheckBox()
                widget.setChecked(default_val)
            elif isinstance(default_val, float):
                widget = QDoubleSpinBox()
                widget.setRange(0.01, 500.0)
                widget.setSingleStep(0.1)
                widget.setValue(default_val)
            elif isinstance(default_val, int):
                widget = QSpinBox()
                widget.setRange(1, 500)
                widget.setValue(default_val)
            else:
                widget = QLineEdit(str(default_val))
            self.params_layout.addRow(label, widget)
            self._param_widgets[param_name] = widget

    def _collect_params(self) -> dict:
        params = {}
        for name, widget in self._param_widgets.items():
            if isinstance(widget, QCheckBox):
                params[name] = widget.isChecked()
            elif isinstance(widget, QDoubleSpinBox):
                params[name] = widget.value()
            elif isinstance(widget, QSpinBox):
                params[name] = widget.value()
            elif isinstance(widget, QLineEdit):
                try:
                    params[name] = float(widget.text())
                except ValueError:
                    params[name] = widget.text()
        return params

    def _build_config(self) -> StrategyConfig:
        return StrategyConfig(
            name=self.strategy_name.text() or "策略",
            strategy_type=self.strategy_type.currentData(),
            params=self._collect_params(),
            stop_loss=self.stop_loss.value(),
            take_profit=self.take_profit.value(),
            max_hold_days=self.max_hold_days.value(),
        )

    def _preview_chart(self):
        if self._df.empty:
            QMessageBox.information(self, "提示", "请先在「数据管理」中加载数据")
            return
        df = add_all_indicators(self._df.copy())
        cfg = self._build_config()
        strategy = build_strategy(cfg)
        df = strategy.run(df)

        # 叠加均线和布林带
        overlay = [c for c in df.columns if c.startswith("ma") and not c.startswith("ma_")]
        if "boll_mid" in df.columns:
            overlay += ["boll_mid"]

        self.kline_widget.plot(df, title=f"{self._current_code} —— {cfg.name}", indicators=overlay)
        self.indicator_widget.plot(df)

    def _emit_strategy(self):
        if self._df.empty:
            QMessageBox.information(self, "提示", "请先在「数据管理」中加载数据")
            return
        cfg = self._build_config()
        self.strategy_ready.emit(cfg, self._df)

    def load_data(self, code: str, df: pd.DataFrame):
        """由主窗口调用，注入数据"""
        self._current_code = code
        self._df = df
        n = len(df)
        start = str(df["date"].min())[:10] if not df.empty else ""
        end = str(df["date"].max())[:10] if not df.empty else ""
        self.data_label.setText(f"已加载：{code}  |  {start} ~ {end}  |  共 {n} 条")
        self._preview_chart()
