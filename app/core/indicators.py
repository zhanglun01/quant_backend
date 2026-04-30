"""技术指标计算 —— 基于 pandas，不依赖 pandas_ta（避免安装问题）"""
import numpy as np
import pandas as pd


def _ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def _sma(series: pd.Series, period: int) -> pd.Series:
    return series.rolling(window=period).mean()


def add_ma(df: pd.DataFrame, periods: list = None) -> pd.DataFrame:
    """移动平均线 MA"""
    periods = periods or [5, 10, 20, 60]
    for p in periods:
        df[f"ma{p}"] = _sma(df["close"], p)
    return df


def add_ema(df: pd.DataFrame, periods: list = None) -> pd.DataFrame:
    """指数移动平均 EMA"""
    periods = periods or [12, 26]
    for p in periods:
        df[f"ema{p}"] = _ema(df["close"], p)
    return df


def add_macd(df: pd.DataFrame, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    """MACD 指标"""
    ema_fast = _ema(df["close"], fast)
    ema_slow = _ema(df["close"], slow)
    df["macd_dif"] = ema_fast - ema_slow
    df["macd_dea"] = _ema(df["macd_dif"], signal)
    df["macd_hist"] = (df["macd_dif"] - df["macd_dea"]) * 2
    return df


def add_rsi(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """RSI 相对强弱指数"""
    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    df[f"rsi{period}"] = 100 - 100 / (1 + rs)
    return df


def add_bollinger(df: pd.DataFrame, period: int = 20, std_mult: float = 2.0) -> pd.DataFrame:
    """布林带"""
    mid = _sma(df["close"], period)
    std = df["close"].rolling(period).std()
    df["boll_mid"] = mid
    df["boll_up"] = mid + std_mult * std
    df["boll_dn"] = mid - std_mult * std
    return df


def add_kdj(df: pd.DataFrame, period: int = 9, m1: int = 3, m2: int = 3) -> pd.DataFrame:
    """KDJ 随机指标"""
    low_min = df["low"].rolling(period).min()
    high_max = df["high"].rolling(period).max()
    rsv = (df["close"] - low_min) / (high_max - low_min).replace(0, np.nan) * 100
    df["kdj_k"] = rsv.ewm(alpha=1 / m1, adjust=False).mean()
    df["kdj_d"] = df["kdj_k"].ewm(alpha=1 / m2, adjust=False).mean()
    df["kdj_j"] = 3 * df["kdj_k"] - 2 * df["kdj_d"]
    return df


def add_volume_ma(df: pd.DataFrame, periods: list = None) -> pd.DataFrame:
    """成交量均线"""
    periods = periods or [5, 10, 20]
    for p in periods:
        df[f"vol_ma{p}"] = _sma(df["volume"], p)
    return df


def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """平均真实波幅 ATR"""
    high_low = df["high"] - df["low"]
    high_cp = (df["high"] - df["close"].shift()).abs()
    low_cp = (df["low"] - df["close"].shift()).abs()
    tr = pd.concat([high_low, high_cp, low_cp], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / period, adjust=False).mean()
    return df


def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """一次性计算所有指标"""
    df = df.copy()
    df = add_ma(df, [5, 10, 20, 60])
    df = add_macd(df)
    df = add_rsi(df)
    df = add_bollinger(df)
    df = add_kdj(df)
    df = add_volume_ma(df, [5, 10, 20])
    df = add_atr(df)
    return df
