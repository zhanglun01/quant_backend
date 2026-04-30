"""走势预测参考面板"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QLabel, QLineEdit, QPushButton, QTextEdit,
    QProgressBar, QSplitter, QFrame, QGridLayout,
    QMessageBox,
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont, QColor
import pandas as pd

from app.data import manager
from app.core import predictor
from app.core.indicators import add_all_indicators
from app.ui.widgets.chart_canvas import KLineWidget, IndicatorChartWidget


class DataFetchWorker(QThread):
    """在后台线程拉取股票数据，避免主线程阻塞"""
    finished = Signal(pd.DataFrame)
    progress = Signal(str)
    error = Signal(str)

    def __init__(self, code):
        super().__init__()
        self.code = code

    def run(self):
        try:
            df = manager.get_stock_data(
                self.code,
                auto_fetch=True,
                progress_cb=lambda m: self.progress.emit(m),
            )
            self.finished.emit(df)
        except Exception as e:
            import traceback
            self.error.emit(traceback.format_exc())


class PredictWorker(QThread):
    finished = Signal(object, pd.DataFrame)
    error = Signal(str)

    def __init__(self, code, df):
        super().__init__()
        self.code = code
        self.df = df

    def run(self):
        try:
            result = predictor.analyze(self.df, self.code)
            df_ind = add_all_indicators(self.df.copy())
            self.finished.emit(result, df_ind)
        except Exception as e:
            import traceback
            self.error.emit(traceback.format_exc())


class PredictPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._df: pd.DataFrame = pd.DataFrame()
        self._current_code: str = ""
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)

        # 顶部搜索栏
        top = QGroupBox("分析标的")
        top_layout = QHBoxLayout(top)
        top_layout.addWidget(QLabel("股票代码:"))
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("输入代码后按 Enter 分析")
        self.code_input.setMaximumWidth(140)
        self.code_input.returnPressed.connect(self._analyze)
        top_layout.addWidget(self.code_input)
        self.btn_analyze = QPushButton("开始分析")
        self.btn_analyze.clicked.connect(self._analyze)
        top_layout.addWidget(self.btn_analyze)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setVisible(False)
        self.progress.setMaximumWidth(120)
        top_layout.addWidget(self.progress)
        self.status_label = QLabel("请输入股票代码进行技术面分析")
        self.status_label.setStyleSheet("color: #6c7086; font-size: 11px;")
        top_layout.addWidget(self.status_label)
        top_layout.addStretch()
        layout.addWidget(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # ── 左：分析结果 ──────────────────────────────
        left = QWidget()
        left.setMaximumWidth(400)
        left_layout = QVBoxLayout(left)
        left_layout.setSpacing(8)

        # 趋势评分卡
        self.score_card = QFrame()
        self.score_card.setFrameShape(QFrame.Shape.StyledPanel)
        self.score_card.setStyleSheet("QFrame { background: #313244; border-radius: 8px; }")
        score_layout = QVBoxLayout(self.score_card)
        self.trend_label = QLabel("--")
        self.trend_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.trend_label.setFont(QFont("PingFang SC", 20, QFont.Weight.Bold))
        self.score_label = QLabel("综合评分：--")
        self.score_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.score_label.setStyleSheet("color: #89b4fa; font-size: 13px;")
        score_layout.addWidget(self.trend_label)
        score_layout.addWidget(self.score_label)
        left_layout.addWidget(self.score_card)

        # 关键点位
        grp_levels = QGroupBox("关键点位")
        levels_layout = QGridLayout(grp_levels)
        levels_layout.addWidget(QLabel("支撑位:"), 0, 0)
        self.support_label = QLabel("--")
        self.support_label.setStyleSheet("color: #a6e3a1; font-weight: bold;")
        levels_layout.addWidget(self.support_label, 0, 1)
        levels_layout.addWidget(QLabel("阻力位:"), 1, 0)
        self.resistance_label = QLabel("--")
        self.resistance_label.setStyleSheet("color: #f38ba8; font-weight: bold;")
        levels_layout.addWidget(self.resistance_label, 1, 1)
        levels_layout.addWidget(QLabel("短期偏向:"), 2, 0)
        self.bias_label = QLabel("--")
        self.bias_label.setStyleSheet("font-weight: bold;")
        levels_layout.addWidget(self.bias_label, 2, 1)
        left_layout.addWidget(grp_levels)

        # 综合摘要
        grp_summary = QGroupBox("综合分析摘要")
        summary_layout = QVBoxLayout(grp_summary)
        self.summary_text = QTextEdit()
        self.summary_text.setReadOnly(True)
        self.summary_text.setFont(QFont("Courier New", 10))
        self.summary_text.setMinimumHeight(200)
        summary_layout.addWidget(self.summary_text)
        left_layout.addWidget(grp_summary)

        # 免责声明
        disclaimer = QLabel("⚠ 本分析仅基于历史技术指标，不构成任何投资建议。股市有风险，投资须谨慎。")
        disclaimer.setWordWrap(True)
        disclaimer.setStyleSheet("color: #6c7086; font-size: 10px; padding: 4px;")
        left_layout.addWidget(disclaimer)
        left_layout.addStretch()

        splitter.addWidget(left)

        # ── 右：K 线 & 指标图 ─────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        from PySide6.QtWidgets import QTabWidget
        chart_tabs = QTabWidget()
        self.kline_widget = KLineWidget()
        self.indicator_widget = IndicatorChartWidget()
        chart_tabs.addTab(self.kline_widget, "K 线图")
        chart_tabs.addTab(self.indicator_widget, "技术指标")
        right_layout.addWidget(chart_tabs)
        splitter.addWidget(right)

        splitter.setSizes([400, 700])
        layout.addWidget(splitter)

    def load_data(self, code: str, df: pd.DataFrame):
        """主窗口注入数据"""
        self._current_code = code
        self._df = df
        self.code_input.setText(code)

    def _analyze(self):
        code = self.code_input.text().strip()
        if not code:
            QMessageBox.information(self, "提示", "请输入股票代码")
            return

        # 如果当前代码与已加载数据不同，先在后台拉取数据
        if code != self._current_code or self._df.empty:
            self.btn_analyze.setEnabled(False)
            self.progress.setVisible(True)
            self.status_label.setText(f"正在获取 {code} 数据…")
            self._fetch_worker = DataFetchWorker(code)
            self._fetch_worker.progress.connect(self.status_label.setText)
            self._fetch_worker.finished.connect(
                lambda df, c=code: self._on_data_ready(c, df)
            )
            self._fetch_worker.error.connect(self._on_error)
            self._fetch_worker.start()
        else:
            self._start_predict(code)

    def _on_data_ready(self, code: str, df: pd.DataFrame):
        """数据拉取完成后的回调"""
        if df.empty:
            self.progress.setVisible(False)
            self.btn_analyze.setEnabled(True)
            self.status_label.setText(f"{code} 数据获取失败")
            return
        self._current_code = code
        self._df = df
        self._start_predict(code)

    def _start_predict(self, code: str):
        """启动技术分析 worker"""
        self.btn_analyze.setEnabled(False)
        self.progress.setVisible(True)
        self.status_label.setText(f"正在分析 {code}…")
        self._worker = PredictWorker(code, self._df)
        self._worker.finished.connect(self._on_result)
        self._worker.error.connect(self._on_error)
        self._worker.start()

    def _on_result(self, result: predictor.PredictResult, df_ind: pd.DataFrame):
        self.btn_analyze.setEnabled(True)
        self.progress.setVisible(False)
        self.status_label.setText(f"{result.code} 分析完成")

        # 趋势标签颜色
        trend_colors = {
            "强势上涨": "#a6e3a1",
            "温和上涨": "#94e2d5",
            "震荡": "#f9e2af",
            "温和下跌": "#fab387",
            "强势下跌": "#f38ba8",
        }
        color = trend_colors.get(result.trend, "#cdd6f4")
        self.trend_label.setText(result.trend)
        self.trend_label.setStyleSheet(f"color: {color};")
        self.score_label.setText(f"综合评分：{result.trend_score:+.0f} / 100")

        if result.support_levels:
            self.support_label.setText("  /  ".join(f"{v:.2f}" for v in result.support_levels[-2:]))
        if result.resistance_levels:
            self.resistance_label.setText("  /  ".join(f"{v:.2f}" for v in result.resistance_levels[:2]))

        bias_color = "#a6e3a1" if "多" in result.short_term_bias else (
            "#f38ba8" if "空" in result.short_term_bias else "#f9e2af"
        )
        self.bias_label.setText(result.short_term_bias)
        self.bias_label.setStyleSheet(f"color: {bias_color}; font-weight: bold;")

        self.summary_text.setPlainText(result.summary)

        # 更新图表
        overlay = [c for c in df_ind.columns if c.startswith("ma") and not c.startswith("ma_")]
        if "boll_mid" in df_ind.columns:
            overlay += ["boll_mid"]
        self.kline_widget.plot(df_ind, title=f"{result.code} —— 技术分析", indicators=overlay)
        self.indicator_widget.plot(df_ind)

    def _on_error(self, msg: str):
        self.btn_analyze.setEnabled(True)
        self.progress.setVisible(False)
        self.status_label.setText("分析出错")
        QMessageBox.critical(self, "分析错误", msg)
