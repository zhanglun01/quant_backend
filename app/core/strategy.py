"""策略基类与内置策略"""
from dataclasses import dataclass, field
from typing import Dict, Any, List
import pandas as pd
import numpy as np
from app.core.indicators import (
    add_ma, add_macd, add_rsi, add_bollinger, add_kdj, add_volume_ma, add_atr
)


@dataclass
class StrategyConfig:
    """策略参数容器"""
    name: str = "自定义策略"
    strategy_type: str = "ma_cross"     # ma_cross / macd / rsi / bollinger / kdj
    params: Dict[str, Any] = field(default_factory=dict)
    stop_loss: float = 0.05             # 止损比例，0 表示不启用
    take_profit: float = 0.15           # 止盈比例，0 表示不启用
    max_hold_days: int = 0              # 最大持仓天数，0 不限制


class BaseStrategy:
    """策略基类"""

    def __init__(self, config: StrategyConfig):
        self.config = config

    def prepare(self, df: pd.DataFrame) -> pd.DataFrame:
        """添加所需指标，子类覆盖"""
        return df

    def generate_signals(self, df: pd.DataFrame) -> pd.Series:
        """
        生成买卖信号序列。
        返回 Series: 1=买入, -1=卖出, 0=无信号
        """
        raise NotImplementedError

    def run(self, df: pd.DataFrame) -> pd.DataFrame:
        """准备数据并生成信号，返回带 signal 列的 DataFrame"""
        df = self.prepare(df.copy())
        df["signal"] = self.generate_signals(df)
        return df


# ─────────────── 内置策略 ────────────────

class MACrossStrategy(BaseStrategy):
    """双均线交叉策略"""

    def prepare(self, df):
        fast = self.config.params.get("fast_period", 5)
        slow = self.config.params.get("slow_period", 20)
        return add_ma(df, [fast, slow])

    def generate_signals(self, df):
        fast = self.config.params.get("fast_period", 5)
        slow = self.config.params.get("slow_period", 20)
        fa, sl = f"ma{fast}", f"ma{slow}"
        signal = pd.Series(0, index=df.index)
        # 金叉买入
        cross_up = (df[fa] > df[sl]) & (df[fa].shift(1) <= df[sl].shift(1))
        # 死叉卖出
        cross_dn = (df[fa] < df[sl]) & (df[fa].shift(1) >= df[sl].shift(1))
        signal[cross_up] = 1
        signal[cross_dn] = -1
        return signal


class MACDStrategy(BaseStrategy):
    """MACD 策略"""

    def prepare(self, df):
        fast = self.config.params.get("fast", 12)
        slow = self.config.params.get("slow", 26)
        sig = self.config.params.get("signal", 9)
        from app.core.indicators import _ema
        ema_fast = _ema(df["close"], fast)
        ema_slow = _ema(df["close"], slow)
        df["macd_dif"] = ema_fast - ema_slow
        df["macd_dea"] = _ema(df["macd_dif"], sig)
        df["macd_hist"] = (df["macd_dif"] - df["macd_dea"]) * 2
        return df

    def generate_signals(self, df):
        signal = pd.Series(0, index=df.index)
        # DIF 上穿 DEA
        cross_up = (df["macd_dif"] > df["macd_dea"]) & (df["macd_dif"].shift(1) <= df["macd_dea"].shift(1))
        cross_dn = (df["macd_dif"] < df["macd_dea"]) & (df["macd_dif"].shift(1) >= df["macd_dea"].shift(1))
        # 零轴上方有效
        buy_zone = self.config.params.get("zero_filter", False)
        if buy_zone:
            cross_up = cross_up & (df["macd_dif"] > 0)
        signal[cross_up] = 1
        signal[cross_dn] = -1
        return signal


class RSIStrategy(BaseStrategy):
    """RSI 超买超卖策略"""

    def prepare(self, df):
        period = self.config.params.get("period", 14)
        return add_rsi(df, period)

    def generate_signals(self, df):
        period = self.config.params.get("period", 14)
        oversold = self.config.params.get("oversold", 30)
        overbought = self.config.params.get("overbought", 70)
        col = f"rsi{period}"
        signal = pd.Series(0, index=df.index)
        # 超卖反弹买入
        buy = (df[col] > oversold) & (df[col].shift(1) <= oversold)
        # 超买回落卖出
        sell = (df[col] < overbought) & (df[col].shift(1) >= overbought)
        signal[buy] = 1
        signal[sell] = -1
        return signal


class BollingerStrategy(BaseStrategy):
    """布林带策略"""

    def prepare(self, df):
        period = self.config.params.get("period", 20)
        std = self.config.params.get("std_mult", 2.0)
        return add_bollinger(df, period, std)

    def generate_signals(self, df):
        signal = pd.Series(0, index=df.index)
        # 均值回归入场：价格从下轨外侧收回（确认反弹）
        buy = (df["close"] > df["boll_dn"]) & (df["close"].shift(1) <= df["boll_dn"].shift(1))
        # 均值回归离场：价格从上轨外侧收回（确认见顶）
        sell = (df["close"] < df["boll_up"]) & (df["close"].shift(1) >= df["boll_up"].shift(1))
        signal[buy] = 1
        signal[sell] = -1
        return signal


class KDJStrategy(BaseStrategy):
    """KDJ 超买超卖策略"""

    def prepare(self, df):
        period = self.config.params.get("period", 9)
        return add_kdj(df, period)

    def generate_signals(self, df):
        oversold = self.config.params.get("oversold", 20)
        overbought = self.config.params.get("overbought", 80)
        signal = pd.Series(0, index=df.index)
        # K 上穿 D 且在超卖区
        kd_cross_up = (df["kdj_k"] > df["kdj_d"]) & (df["kdj_k"].shift(1) <= df["kdj_d"].shift(1))
        kd_cross_dn = (df["kdj_k"] < df["kdj_d"]) & (df["kdj_k"].shift(1) >= df["kdj_d"].shift(1))
        buy = kd_cross_up & (df["kdj_k"] < oversold + 20)
        sell = kd_cross_dn & (df["kdj_k"] > overbought - 20)
        signal[buy] = 1
        signal[sell] = -1
        return signal


class TrendPullbackStrategy(BaseStrategy):
    """
    趋势回调买入策略（推荐趋势交易者）
    ─────────────────────────────────
    逻辑：
      1. 趋势确认：MA10 斜率向上（5日内 MA10 上升）→ 中期趋势仍向上
      2. 回调买入：RSI(7) 从超卖区（<42）向上突破 → 回调到低点后企稳
      3. 趋势卖出：RSI 超买后回落（>72）OR MA10 连续下行 → 退出
    适合风格：存储/半导体等趋势板块，趋势中"回调买低、高点止盈"
    说明：放宽趋势过滤（MA斜率>MA位置），避免深度回调时错过信号
    """

    def prepare(self, df):
        trend_p = self.config.params.get("trend_period", 10)
        rsi_p = self.config.params.get("rsi_period", 7)
        df = add_ma(df, [trend_p, trend_p * 2])
        df = add_rsi(df, rsi_p)
        return df

    def generate_signals(self, df):
        trend_p = self.config.params.get("trend_period", 10)
        rsi_p = self.config.params.get("rsi_period", 7)
        oversold = self.config.params.get("oversold", 42)
        overbought = self.config.params.get("overbought", 72)
        slope_window = self.config.params.get("slope_window", 5)

        ma_col = f"ma{trend_p}"
        ma2_col = f"ma{trend_p * 2}"
        rsi_col = f"rsi{rsi_p}"
        signal = pd.Series(0, index=df.index)

        # 趋势向上：MA10 比 5 天前更高（斜率为正），或价格在 MA20 上方
        ma_rising = df[ma_col] > df[ma_col].shift(slope_window)
        above_ma2 = df["close"] > df[ma2_col]
        in_uptrend = ma_rising | above_ma2

        # 买入：趋势向上 + RSI 从超卖区回升突破
        rsi_exit_oversold = (df[rsi_col] > oversold) & (df[rsi_col].shift(1) <= oversold)
        buy = in_uptrend & rsi_exit_oversold

        # 卖出：RSI 超买回落 OR MA10 死叉 MA20（趋势真正破坏，而非每日微小下行）
        rsi_exit_overbought = (df[rsi_col] < overbought) & (df[rsi_col].shift(1) >= overbought)
        ma_death_cross = (df[ma_col] < df[ma2_col]) & (df[ma_col].shift(1) >= df[ma2_col].shift(1))
        sell = rsi_exit_overbought | ma_death_cross

        signal[buy] = 1
        signal[sell] = -1
        return signal



class VolumeMACrossStrategy(BaseStrategy):
    """量价均线组合策略（价格均线金叉 + 成交量放量确认买入；死叉直接卖出）"""

    def prepare(self, df):
        fast = self.config.params.get("fast_period", 5)
        slow = self.config.params.get("slow_period", 20)
        df = add_ma(df, [fast, slow])
        df = add_volume_ma(df, [20])
        return df

    def generate_signals(self, df):
        fast = self.config.params.get("fast_period", 5)
        slow = self.config.params.get("slow_period", 20)
        vol_mult = self.config.params.get("vol_multiplier", 1.2)
        fa, sl = f"ma{fast}", f"ma{slow}"
        signal = pd.Series(0, index=df.index)
        cross_up = (df[fa] > df[sl]) & (df[fa].shift(1) <= df[sl].shift(1))
        cross_dn = (df[fa] < df[sl]) & (df[fa].shift(1) >= df[sl].shift(1))
        # 买入需量能放大确认；卖出只需死叉，无需量能条件
        volume_confirm = df["volume"] > df["vol_ma20"] * vol_mult
        signal[cross_up & volume_confirm] = 1
        signal[cross_dn] = -1
        return signal


# ─── 策略注册表 ───────────────────────────
STRATEGY_REGISTRY = {
    "ma_cross": ("双均线交叉", MACrossStrategy),
    "macd": ("MACD 策略", MACDStrategy),
    "rsi": ("RSI 超买超卖", RSIStrategy),
    "bollinger": ("布林带策略", BollingerStrategy),
    "kdj": ("KDJ 策略", KDJStrategy),
    "vol_ma_cross": ("量价均线组合", VolumeMACrossStrategy),
    "trend_pullback": ("趋势回调买入", TrendPullbackStrategy),
}

# 各策略默认参数
DEFAULT_PARAMS = {
    "ma_cross": {"fast_period": 5, "slow_period": 20},
    "macd": {"fast": 12, "slow": 26, "signal": 9, "zero_filter": False},
    "rsi": {"period": 14, "oversold": 30, "overbought": 70},
    "bollinger": {"period": 20, "std_mult": 2.0},
    "kdj": {"period": 9, "oversold": 20, "overbought": 80},
    "vol_ma_cross": {"fast_period": 5, "slow_period": 20, "vol_multiplier": 1.2},
    "trend_pullback": {"trend_period": 10, "rsi_period": 7, "oversold": 42, "overbought": 72, "slope_window": 5},
}


def build_strategy(config: StrategyConfig) -> BaseStrategy:
    _, cls = STRATEGY_REGISTRY[config.strategy_type]
    return cls(config)
