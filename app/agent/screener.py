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
