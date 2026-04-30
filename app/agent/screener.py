"""股票筛选条件定义与筛选函数"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List
import pandas as pd


@dataclass
class ScreenCriteria:
    # ── 基本面 ──────────────────────────────────────────────
    market_cap_min: float = 20.0       # 总市值下限（亿元）
    market_cap_max: float = 2000.0     # 总市值上限（亿元）
    float_cap_min: float = 10.0        # 流通市值下限（亿元）
    float_cap_max: float = 1000.0      # 流通市值上限（亿元）
    pe_min: float = 0.0                # PE 下限（0=不限）
    pe_max: float = 100.0              # PE 上限
    pb_min: float = 0.0
    pb_max: float = 20.0
    turnover_min: float = 1.0          # 换手率下限（%）
    turnover_max: float = 20.0         # 换手率上限（%）
    volume_ratio_min: float = 0.5      # 量比下限
    pct_change_min: float = -9.9       # 今日涨跌幅下限（%）
    pct_change_max: float = 9.9        # 今日涨跌幅上限（%）

    # ── 技术指标 ─────────────────────────────────────────────
    rsi_min: float = 20.0
    rsi_max: float = 70.0
    macd_states: List[str] = field(default_factory=list)
    ma_arrange: List[str] = field(default_factory=list)
    bb_position: List[str] = field(default_factory=list)
    five_day_return_min: float = -15.0
    five_day_return_max: float = 10.0
    require_above_ma20: bool = False
    require_volume_pullback: bool = False

    # ── 排除条件 ─────────────────────────────────────────────
    exclude_st: bool = True
    exclude_kechuang: bool = False
    exclude_bse: bool = True
    min_listing_days: int = 180
    exclude_limit_stocks: bool = True

    @classmethod
    def from_dict(cls, d: dict) -> "ScreenCriteria":
        """从字典创建，未指定字段保持默认值"""
        defaults = cls()
        for k, v in d.items():
            if hasattr(defaults, k):
                setattr(defaults, k, v)
        return defaults

    def to_dict(self) -> dict:
        import dataclasses
        return dataclasses.asdict(self)


def fundamental_filter(df_spot: pd.DataFrame, criteria: ScreenCriteria) -> List[str]:
    """
    对 akshare stock_zh_a_spot_em() 返回的实时行情 DataFrame 做基本面筛选。
    返回通过筛选的股票代码列表。

    df_spot 必须包含列：代码, 名称, 涨跌幅, 换手率, 市盈率-动态, 市净率,
                        总市值, 流通市值, 量比
    """
    df = df_spot.copy()

    # 统一代码格式
    df["_code"] = df["代码"].astype(str).str.strip()

    # 1. 排除 ST/*ST
    if criteria.exclude_st:
        df = df[~df["名称"].str.contains("ST", na=False)]

    # 2. 排除科创板（688xxx）
    if criteria.exclude_kechuang:
        df = df[~df["_code"].str.startswith("688")]

    # 3. 排除北交所（代码 8 开头且 ≤ 5 位）
    if criteria.exclude_bse:
        df = df[~(df["_code"].str.startswith("8") & (df["_code"].str.len() <= 5))]

    # 4. 排除涨跌停（涨跌幅 >= 9.9% 或 <= -9.9%）
    if criteria.exclude_limit_stocks:
        pct = pd.to_numeric(df["涨跌幅"], errors="coerce").fillna(0)
        df = df[(pct > criteria.pct_change_min) & (pct < criteria.pct_change_max)]

    # 5. 涨跌幅范围
    pct = pd.to_numeric(df["涨跌幅"], errors="coerce").fillna(0)
    df = df[(pct >= criteria.pct_change_min) & (pct <= criteria.pct_change_max)]

    # 6. 换手率
    turnover = pd.to_numeric(df["换手率"], errors="coerce").fillna(0)
    df = df[(turnover >= criteria.turnover_min) & (turnover <= criteria.turnover_max)]

    # 7. 量比
    vr = pd.to_numeric(df["量比"], errors="coerce").fillna(0)
    df = df[vr >= criteria.volume_ratio_min]

    # 8. 总市值（akshare 返回单位为元，转亿元）
    cap = pd.to_numeric(df["总市值"], errors="coerce").fillna(0) / 1e8
    df = df[(cap >= criteria.market_cap_min) & (cap <= criteria.market_cap_max)]

    # 9. 流通市值
    float_cap = pd.to_numeric(df["流通市值"], errors="coerce").fillna(0) / 1e8
    df = df[(float_cap >= criteria.float_cap_min) & (float_cap <= criteria.float_cap_max)]

    # 10. PE（0=不限；负值排除）
    if criteria.pe_max > 0:
        pe = pd.to_numeric(df["市盈率-动态"], errors="coerce")
        df = df[(pe > 0) & (pe <= criteria.pe_max)]

    # 11. PB
    if criteria.pb_max > 0:
        pb = pd.to_numeric(df["市净率"], errors="coerce")
        df = df[(pb > 0) & (pb <= criteria.pb_max)]

    return df["_code"].tolist()


from app.core.indicators import add_all_indicators


def technical_filter(df: pd.DataFrame, criteria: ScreenCriteria):
    """
    对日线数据做技术面筛选。
    返回 (passed: bool, info: dict)，info 包含各指标当前值。
    """
    df = add_all_indicators(df.copy())
    df = df.dropna(subset=["close"]).reset_index(drop=True)

    if len(df) < 30:
        return False, {}

    last = df.iloc[-1]
    prev5 = df.tail(5)
    info = {}

    # ── RSI ──────────────────────────────────────────────────
    rsi_val = float(last.get("rsi14", 50.0))
    info["rsi"] = round(rsi_val, 2)
    if not (criteria.rsi_min <= rsi_val <= criteria.rsi_max):
        return False, info

    # ── 近5日涨幅 ──────────────────────────────────────────────
    if len(prev5) >= 2:
        five_day_ret = float(
            (last["close"] - prev5.iloc[0]["close"]) / prev5.iloc[0]["close"] * 100
        )
    else:
        five_day_ret = 0.0
    info["five_day_return"] = round(five_day_ret, 2)
    if not (criteria.five_day_return_min <= five_day_ret <= criteria.five_day_return_max):
        return False, info

    # ── MACD 状态 ─────────────────────────────────────────────
    macd_state = _get_macd_state(last)
    info["macd_state"] = macd_state
    if criteria.macd_states and macd_state not in criteria.macd_states:
        return False, info

    # ── 均线排列 ───────────────────────────────────────────────
    ma_arr = _get_ma_arrange(df)
    info["ma_arrange"] = ma_arr
    if criteria.ma_arrange and ma_arr not in criteria.ma_arrange:
        return False, info

    # ── 价格在 MA20 上方 ──────────────────────────────────────
    if criteria.require_above_ma20 and "ma20" in df.columns:
        if last["close"] < last["ma20"]:
            return False, info

    # ── 缩量回调 ──────────────────────────────────────────────
    if criteria.require_volume_pullback and "vol_ma20" in df.columns:
        recent3_vol = df.tail(3)["volume"]
        vol_ma20 = last["vol_ma20"]
        if not (recent3_vol < vol_ma20).all():
            return False, info

    return True, info


def _get_macd_state(last) -> str:
    dif = last.get("macd_dif", 0)
    dea = last.get("macd_dea", 0)
    if pd.isna(dif) or pd.isna(dea):
        return "未知"
    if dif > dea and dif > 0:
        return "零轴上"
    if dif > dea and dif <= 0:
        return "金叉"
    if dif < dea and dif < 0:
        return "零轴下"
    return "死叉"


def _get_ma_arrange(df) -> str:
    if "ma5" not in df.columns or "ma20" not in df.columns:
        return "未知"
    last = df.iloc[-1]
    ma5, ma20 = last.get("ma5"), last.get("ma20")
    if pd.isna(ma5) or pd.isna(ma20):
        return "未知"
    if ma5 > ma20:
        return "多头"
    return "空头"


def score_stocks(candidates: list, criteria: ScreenCriteria) -> list:
    """
    对通过筛选的候选股票加权评分并降序排列。
    candidates: [{"code", "name", "tech_info": {...}, "backtest_sharpe"?: float}, ...]
    返回追加了 "score" 字段的列表，按 score 降序。
    """
    for item in candidates:
        info = item.get("tech_info", {})
        score = 0.0

        # RSI 适中度（40~60 最佳，得满分）
        rsi = info.get("rsi", 50.0)
        rsi_score = max(0.0, 1.0 - abs(rsi - 50.0) / 30.0)
        score += rsi_score * 20.0

        # 近5日涨幅（回调约 -5% ~ +3% 最佳）
        ret = info.get("five_day_return", 0.0)
        ret_score = max(0.0, 1.0 - abs(ret + 1.0) / 8.0)  # 以 -1% 为中心
        score += ret_score * 15.0

        # MACD 状态加分
        macd_bonus = {"零轴上": 20.0, "金叉": 15.0, "死叉": 5.0, "零轴下": 0.0}
        score += macd_bonus.get(info.get("macd_state", ""), 5.0)

        # 均线排列加分
        ma_bonus = {"多头": 20.0, "空头": 0.0}
        score += ma_bonus.get(info.get("ma_arrange", ""), 5.0)

        # 回测夏普比率（若有）
        sharpe = item.get("backtest_sharpe", 0.0) or 0.0
        score += min(sharpe * 10.0, 25.0)

        item["score"] = round(score, 2)

    return sorted(candidates, key=lambda x: x["score"], reverse=True)
