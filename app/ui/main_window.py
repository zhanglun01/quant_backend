"""主窗口"""
from PySide6.QtWidgets import (
    QMainWindow, QTabWidget, QStatusBar, QWidget,
    QLabel, QVBoxLayout,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
import pandas as pd

from app.ui.panels.data_panel import DataPanel
from app.ui.panels.strategy_panel import StrategyPanel
from app.ui.panels.backtest_panel import BacktestPanel
from app.ui.panels.predict_panel import PredictPanel
from app.ui.panels.paper_trading_panel import PaperTradingPanel
from app.ui.panels.real_trading_panel import RealTradingPanel


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("数据分析")
        self.resize(1400, 900)
        self.setMinimumSize(1100, 700)
        self._init_ui()
        self._connect_signals()

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(0)

        # 顶部标题栏
        title_bar = QLabel(
            "📊  量化策略模拟分析工具  "
            "│  真实交易仅提供信号辅助，每笔交易需在广发证券 App 手动确认，作者不对交易结果负责"
        )
        title_bar.setStyleSheet(
            "background: #181825; color: #6c7086; "
            "font-size: 11px; padding: 4px 10px; border-radius: 4px;"
        )
        layout.addWidget(title_bar)

        # Tab 主体
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.data_panel = DataPanel()
        self.strategy_panel = StrategyPanel()
        self.backtest_panel = BacktestPanel()
        self.predict_panel = PredictPanel()
        self.paper_panel = PaperTradingPanel()
        self.real_panel = RealTradingPanel()

        self.tabs.addTab(self.data_panel, "①  数据管理")
        self.tabs.addTab(self.strategy_panel, "②  策略配置")
        self.tabs.addTab(self.backtest_panel, "③  历史回测")
        self.tabs.addTab(self.predict_panel, "④  走势参考")
        self.tabs.addTab(self.paper_panel, "⑤  模拟交易")
        self.tabs.addTab(self.real_panel, "⑥  真实交易")

        layout.addWidget(self.tabs)

        # 状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪  |  数据来源：akshare  |  纯本地运行，数据不上传云端")

    def _connect_signals(self):
        # 数据加载后广播给其他面板
        self.data_panel.data_loaded.connect(self._on_data_loaded)

        # 策略就绪后传给回测面板并跳转
        self.strategy_panel.strategy_ready.connect(self._on_strategy_ready)
        # 同时通知模拟交易面板
        self.strategy_panel.strategy_ready.connect(self.paper_panel.on_strategy_received)
        # 同时通知真实交易面板
        self.strategy_panel.strategy_ready.connect(self.real_panel.on_strategy_received)

    def _on_data_loaded(self, code: str, df: pd.DataFrame):
        self.strategy_panel.load_data(code, df)
        self.predict_panel.load_data(code, df)
        self.status_bar.showMessage(
            f"已加载 {code}  |  {len(df)} 条数据  "
            f"({str(df['date'].min())[:10]} ~ {str(df['date'].max())[:10]})"
        )

    def _on_strategy_ready(self, cfg, df: pd.DataFrame):
        self.backtest_panel.load_strategy(cfg, df)
        self.tabs.setCurrentIndex(2)
        self.status_bar.showMessage(f"策略「{cfg.name}」已就绪，点击「开始回测」运行")
