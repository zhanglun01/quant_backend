"""图表控件 —— matplotlib 嵌入 PySide6"""
import os
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("QtAgg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.dates as mdates
import matplotlib.patches as mpatches
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
from PySide6.QtWidgets import QWidget, QVBoxLayout
import mplfinance as mpf

from app.config import CHART_STYLE


def _setup_chinese_font() -> str:
    """
    自动检测系统可用中文字体，注册后返回字体族名称。
    优先级：macOS 系统字体 → 已知候选名称 → 降级英文字体
    """
    # 1. 直接扫描 macOS 系统字体目录，找到第一个 .ttf/.otf 中文字体文件并注册
    system_font_dirs = [
        "/System/Library/Fonts",
        "/Library/Fonts",
        os.path.expanduser("~/Library/Fonts"),
    ]
    preferred_files = [
        "PingFang.ttc", "PingFangSC-Regular.otf",
        "STHeiti Light.ttc", "STHeiti Medium.ttc",
        "Songti.ttc", "HiraginoSansGB-W3.ttc",
    ]
    for d in system_font_dirs:
        for fname in preferred_files:
            path = os.path.join(d, fname)
            if os.path.exists(path):
                try:
                    fm.fontManager.addfont(path)
                    prop = fm.FontProperties(fname=path)
                    name = prop.get_name()
                    return name
                except Exception:
                    pass

    # 2. 按名称查找已被 matplotlib 收录的中文字体
    available = {f.name for f in fm.fontManager.ttflist}
    candidates = [
        "PingFang SC", "Heiti SC", "STHeiti", "Songti SC",
        "Hiragino Sans GB", "Arial Unicode MS",
        "Microsoft YaHei", "SimHei", "WenQuanYi Micro Hei",
    ]
    for name in candidates:
        if name in available:
            return name

    # 3. 降级：使用 matplotlib 默认字体，关闭 unicode_minus 避免方块
    return "DejaVu Sans"


_CHINESE_FONT = _setup_chinese_font()

# 屏蔽"字体找不到"的 UserWarning，避免刷屏
warnings.filterwarnings("ignore", message="findfont:.*")

plt.rcParams.update({
    "axes.facecolor": CHART_STYLE["bg_color"],
    "figure.facecolor": CHART_STYLE["bg_color"],
    "axes.edgecolor": CHART_STYLE["grid_color"],
    "axes.labelcolor": CHART_STYLE["text_color"],
    "xtick.color": CHART_STYLE["text_color"],
    "ytick.color": CHART_STYLE["text_color"],
    "text.color": CHART_STYLE["text_color"],
    "grid.color": CHART_STYLE["grid_color"],
    "grid.alpha": 0.4,
    "font.family": [_CHINESE_FONT, "sans-serif"],
    "axes.unicode_minus": False,
})


class ChartCanvas(FigureCanvas):
    def __init__(self, nrows=1, ncols=1, height_ratios=None, parent=None):
        fig, axes = plt.subplots(
            nrows, ncols,
            figsize=(12, 6),
            gridspec_kw={"height_ratios": height_ratios} if height_ratios else None,
        )
        super().__init__(fig)
        self.fig = fig
        self.axes = axes if nrows > 1 or ncols > 1 else [axes]
        self.setParent(parent)
        fig.tight_layout(pad=1.5)


class KLineWidget(QWidget):
    """K 线图控件（含均线和成交量）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 创建 mplfinance 风格的自定义图
        self.canvas = ChartCanvas(nrows=2, height_ratios=[3, 1], parent=self)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.setStyleSheet(
            "background: #313244; color: #cdd6f4; border: none;"
        )
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

    def plot(self, df: pd.DataFrame, title: str = "", indicators: list = None):
        """
        绘制 K 线 + 均线 + 成交量。

        Parameters
        ----------
        df         : 包含 date, open, high, low, close, volume 及指标列的 DataFrame
        title      : 图表标题
        indicators : 要叠加的列名列表，如 ['ma5', 'ma20', 'boll_up']
        """
        for ax in self.canvas.axes:
            ax.clear()

        ax_price = self.canvas.axes[0]
        ax_vol = self.canvas.axes[1]

        if df.empty:
            return

        df = df.copy()
        df["date"] = pd.to_datetime(df["date"])
        x = np.arange(len(df))
        dates = df["date"].dt.strftime("%Y-%m-%d")

        # ── K 线 ──
        up = df["close"] >= df["open"]
        up_color = CHART_STYLE["up_color"]
        dn_color = CHART_STYLE["down_color"]

        for xi, (_, row) in enumerate(df.iterrows()):
            o, c = row["open"], row["close"]
            h, l = row["high"], row["low"]
            color = up_color if c >= o else dn_color
            ax_price.plot([xi, xi], [l, h], color=color, linewidth=0.8)
            ax_price.bar(xi, abs(c - o), bottom=min(o, c), color=color, width=0.7, linewidth=0)

        # ── 均线 ──
        ma_colors = CHART_STYLE["ma_colors"]
        ma_cols = [c for c in (indicators or []) if c.startswith("ma") and c in df.columns]
        for j, col in enumerate(ma_cols[:4]):
            vals = df[col].values
            valid = ~np.isnan(vals)
            period = col.replace("ma", "")
            ax_price.plot(x[valid], vals[valid], color=ma_colors[j % len(ma_colors)],
                          linewidth=1.2, label=f"均线{period}", alpha=0.9)

        # 布林带
        if indicators and "boll_mid" in indicators and "boll_mid" in df.columns:
            ax_price.plot(x, df["boll_mid"], color="#cba6f7", linewidth=1.0, linestyle="--", label="布林中轨")
            ax_price.fill_between(x, df["boll_dn"], df["boll_up"],
                                   alpha=0.08, color="#cba6f7")

        ax_price.set_title(title, color=CHART_STYLE["text_color"], fontsize=12, pad=8)
        ax_price.set_xlim(-1, len(df))
        ax_price.grid(True, alpha=0.3)
        ax_price.legend(fontsize=8, loc="upper left", facecolor="#313244", edgecolor="none")

        # ── 成交量 ──
        vol_colors = [up_color if c >= o else dn_color
                      for o, c in zip(df["open"], df["close"])]
        ax_vol.bar(x, df["volume"], color=vol_colors, width=0.7, alpha=0.8)
        if "vol_ma5" in df.columns:
            ax_vol.plot(x, df["vol_ma5"], color="#f9e2af", linewidth=1.0, label="量均5")
        ax_vol.set_xlim(-1, len(df))
        ax_vol.set_ylabel("成交量", fontsize=8)
        ax_vol.grid(True, alpha=0.2)

        # X 轴日期标签（每 ~20 根显示一个）
        step = max(1, len(df) // 15)
        ticks = x[::step]
        ax_vol.set_xticks(ticks)
        ax_vol.set_xticklabels([dates.iloc[i] for i in ticks], rotation=30, fontsize=7)
        ax_price.set_xticks(ticks)
        ax_price.set_xticklabels([])

        self.canvas.fig.tight_layout(pad=1.0)
        self.canvas.draw()


class EquityChartWidget(QWidget):
    """权益曲线图（含最大回撤标记）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = ChartCanvas(nrows=2, height_ratios=[3, 1], parent=self)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.setStyleSheet("background: #313244; color: #cdd6f4; border: none;")
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

    def plot(self, equity: pd.Series, benchmark: pd.Series = None,
             trades=None, initial_capital: float = 100_000):
        for ax in self.canvas.axes:
            ax.clear()

        ax_eq = self.canvas.axes[0]
        ax_dd = self.canvas.axes[1]

        if equity.empty:
            return

        x = np.arange(len(equity))
        eq_vals = equity.values
        dates = pd.to_datetime(equity.index)
        date_strs = [d.strftime("%Y-%m-%d") for d in dates]

        # 权益曲线
        ax_eq.plot(x, eq_vals, color="#89b4fa", linewidth=1.5, label="策略净值")
        ax_eq.axhline(initial_capital, color="#6c7086", linewidth=0.8, linestyle="--")

        # 基准（买入持有）
        if benchmark is not None and not benchmark.empty:
            ax_eq.plot(x, benchmark.values, color="#f9e2af", linewidth=1.0,
                       linestyle="--", alpha=0.7, label="基准（买入持有）")

        # 买卖点标记
        if trades:
            for trade in trades:
                try:
                    idx_e = date_strs.index(trade.entry_date)
                    idx_x = date_strs.index(trade.exit_date)
                    ax_eq.axvline(idx_e, color="#a6e3a1", linewidth=0.5, alpha=0.5)
                    ax_eq.axvline(idx_x, color="#f38ba8", linewidth=0.5, alpha=0.5)
                except (ValueError, AttributeError):
                    pass

        ax_eq.legend(fontsize=9, loc="upper left", facecolor="#313244", edgecolor="none")
        ax_eq.set_title("资金曲线", color=CHART_STYLE["text_color"], fontsize=12, pad=8)
        ax_eq.set_xlim(-1, len(equity))
        ax_eq.grid(True, alpha=0.3)

        # 回撤曲线
        peak = np.maximum.accumulate(eq_vals)
        drawdown = (eq_vals - peak) / peak * 100
        ax_dd.fill_between(x, drawdown, 0, color="#f38ba8", alpha=0.4)
        ax_dd.plot(x, drawdown, color="#f38ba8", linewidth=0.8)
        ax_dd.set_xlim(-1, len(equity))
        ax_dd.set_ylabel("回撤%", fontsize=8)
        ax_dd.grid(True, alpha=0.2)

        step = max(1, len(equity) // 15)
        ticks = x[::step]
        ax_dd.set_xticks(ticks)
        ax_dd.set_xticklabels([date_strs[i] for i in ticks], rotation=30, fontsize=7)
        ax_eq.set_xticks(ticks)
        ax_eq.set_xticklabels([])

        self.canvas.fig.tight_layout(pad=1.0)
        self.canvas.draw()


class IndicatorChartWidget(QWidget):
    """辅助指标图（MACD / RSI / KDJ）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = ChartCanvas(nrows=3, height_ratios=[1, 1, 1], parent=self)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.setStyleSheet("background: #313244; color: #cdd6f4; border: none;")
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas)

    def plot(self, df: pd.DataFrame):
        for ax in self.canvas.axes:
            ax.clear()

        if df.empty:
            return

        df = df.copy()
        x = np.arange(len(df))

        # MACD
        ax_macd = self.canvas.axes[0]
        if "macd_dif" in df.columns:
            ax_macd.plot(x, df["macd_dif"], color="#89b4fa", linewidth=1.0, label="差离值")
            ax_macd.plot(x, df["macd_dea"], color="#f9e2af", linewidth=1.0, label="信号线")
            colors = [CHART_STYLE["up_color"] if v >= 0 else CHART_STYLE["down_color"]
                      for v in df["macd_hist"]]
            ax_macd.bar(x, df["macd_hist"], color=colors, width=0.7, alpha=0.8)
            ax_macd.axhline(0, color="#6c7086", linewidth=0.5)
            ax_macd.set_title("MACD 指标", fontsize=9, color=CHART_STYLE["text_color"])
            ax_macd.legend(fontsize=7, loc="upper left", facecolor="#313244", edgecolor="none")
            ax_macd.grid(True, alpha=0.2)

        # RSI
        ax_rsi = self.canvas.axes[1]
        if "rsi14" in df.columns:
            ax_rsi.plot(x, df["rsi14"], color="#cba6f7", linewidth=1.2, label="相对强弱(14)")
            ax_rsi.axhline(70, color="#f38ba8", linewidth=0.8, linestyle="--", alpha=0.6)
            ax_rsi.axhline(30, color="#a6e3a1", linewidth=0.8, linestyle="--", alpha=0.6)
            ax_rsi.fill_between(x, df["rsi14"], 70, where=df["rsi14"] >= 70,
                                 alpha=0.15, color="#f38ba8")
            ax_rsi.fill_between(x, df["rsi14"], 30, where=df["rsi14"] <= 30,
                                 alpha=0.15, color="#a6e3a1")
            ax_rsi.set_ylim(0, 100)
            ax_rsi.set_title("RSI 相对强弱指数(14)", fontsize=9, color=CHART_STYLE["text_color"])
            ax_rsi.grid(True, alpha=0.2)

        # KDJ
        ax_kdj = self.canvas.axes[2]
        if "kdj_k" in df.columns:
            ax_kdj.plot(x, df["kdj_k"], color="#89b4fa", linewidth=1.0, label="K值")
            ax_kdj.plot(x, df["kdj_d"], color="#f9e2af", linewidth=1.0, label="D值")
            ax_kdj.plot(x, df["kdj_j"], color="#f38ba8", linewidth=0.8, label="J值", alpha=0.7)
            ax_kdj.axhline(80, color="#f38ba8", linewidth=0.6, linestyle="--", alpha=0.5)
            ax_kdj.axhline(20, color="#a6e3a1", linewidth=0.6, linestyle="--", alpha=0.5)
            ax_kdj.set_title("KDJ 随机指标", fontsize=9, color=CHART_STYLE["text_color"])
            ax_kdj.legend(fontsize=7, loc="upper left", facecolor="#313244", edgecolor="none")
            ax_kdj.grid(True, alpha=0.2)

        dates = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
        step = max(1, len(df) // 12)
        ticks = x[::step]
        ax_kdj.set_xticks(ticks)
        ax_kdj.set_xticklabels([dates.iloc[i] for i in ticks], rotation=30, fontsize=6)
        for ax in self.canvas.axes[:-1]:
            ax.set_xticks(ticks)
            ax.set_xticklabels([])

        for ax in self.canvas.axes:
            ax.set_xlim(-1, len(df))

        self.canvas.fig.tight_layout(pad=0.8)
        self.canvas.draw()
