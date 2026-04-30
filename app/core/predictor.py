"""
走势预测参考模块
基于技术指标综合打分，给出趋势判断与关键点位。
注意：本模块仅作参考，不构成投资建议。
"""
from dataclasses import dataclass, field
from typing import List, Dict
import numpy as np
import pandas as pd
from app.core.indicators import add_all_indicators


@dataclass
class PredictResult:
    code: str
    name: str = ""
    trend: str = "震荡"          # 强势上涨 / 温和上涨 / 震荡 / 温和下跌 / 强势下跌
    trend_score: float = 0.0     # -100 ~ +100
    support_levels: List[float] = field(default_factory=list)
    resistance_levels: List[float] = field(default_factory=list)
    signals: Dict[str, str] = field(default_factory=dict)  # 指标名 -> 状态描述
    short_term_bias: str = ""    # 短期偏多/偏空
    summary: str = ""            # 综合摘要（3-5 句）
    disclaimer: str = "本预测仅供学习参考，不构成任何投资建议，股市有风险，投资须谨慎。"


def analyze(df: pd.DataFrame, code: str = "", name: str = "") -> PredictResult:
    """
    对传入的日线数据进行技术面综合分析。

    Parameters
    ----------
    df   : 至少包含 (date, open, high, low, close, volume) 的 DataFrame
    code : 股票代码
    name : 股票名称
    """
    df = add_all_indicators(df.copy())
    df = df.dropna().reset_index(drop=True)

    if len(df) < 30:
        return PredictResult(code=code, name=name, summary="数据不足，无法分析。")

    last = df.iloc[-1]
    prev5 = df.iloc[-5:]
    close = last["close"]

    score = 0.0
    signals: Dict[str, str] = {}

    # ── 均线趋势 ──────────────────────────
    ma_score = 0
    if "ma5" in df.columns and "ma20" in df.columns:
        if last["ma5"] > last["ma20"]:
            ma_score += 20
            signals["均线"] = "多头排列（MA5>MA20）"
        else:
            ma_score -= 20
            signals["均线"] = "空头排列（MA5<MA20）"
        if "ma60" in df.columns and last["ma20"] > last["ma60"]:
            ma_score += 10
        elif "ma60" in df.columns:
            ma_score -= 10
    score += ma_score

    # ── MACD ─────────────────────────────
    if "macd_dif" in df.columns:
        dif = last["macd_dif"]
        dea = last["macd_dea"]
        hist = last["macd_hist"]
        if dif > dea and dif > 0:
            score += 20
            signals["MACD"] = f"多头（DIF={dif:.3f}，零轴上方）"
        elif dif > dea and dif <= 0:
            score += 10
            signals["MACD"] = f"底部金叉（DIF={dif:.3f}）"
        elif dif < dea and dif < 0:
            score -= 20
            signals["MACD"] = f"空头（DIF={dif:.3f}，零轴下方）"
        else:
            score -= 10
            signals["MACD"] = f"顶部死叉（DIF={dif:.3f}）"

    # ── RSI ──────────────────────────────
    if "rsi14" in df.columns:
        rsi = last["rsi14"]
        if rsi < 30:
            score += 15
            signals["RSI"] = f"超卖区（RSI={rsi:.1f}），存在反弹预期"
        elif rsi > 70:
            score -= 15
            signals["RSI"] = f"超买区（RSI={rsi:.1f}），注意回调风险"
        elif 40 <= rsi <= 60:
            score += 5
            signals["RSI"] = f"中性区（RSI={rsi:.1f}）"
        elif rsi > 60:
            score += 10
            signals["RSI"] = f"偏强（RSI={rsi:.1f}）"
        else:
            score -= 5
            signals["RSI"] = f"偏弱（RSI={rsi:.1f}）"

    # ── 布林带 ───────────────────────────
    if "boll_up" in df.columns:
        width = (last["boll_up"] - last["boll_dn"]) / last["boll_mid"] * 100
        if close < last["boll_dn"]:
            score += 10
            signals["布林带"] = f"价格触及下轨，超卖信号（带宽{width:.1f}%）"
        elif close > last["boll_up"]:
            score -= 10
            signals["布林带"] = f"价格触及上轨，注意超买（带宽{width:.1f}%）"
        else:
            pos = (close - last["boll_dn"]) / (last["boll_up"] - last["boll_dn"]) * 100
            signals["布林带"] = f"价格处于带内 {pos:.0f}% 位置（带宽{width:.1f}%）"

    # ── KDJ ──────────────────────────────
    if "kdj_k" in df.columns:
        k, d, j = last["kdj_k"], last["kdj_d"], last["kdj_j"]
        if k < 20 and k > d:
            score += 10
            signals["KDJ"] = f"超卖金叉（K={k:.1f},D={d:.1f}）"
        elif k > 80 and k < d:
            score -= 10
            signals["KDJ"] = f"超买死叉（K={k:.1f},D={d:.1f}）"
        else:
            signals["KDJ"] = f"K={k:.1f}, D={d:.1f}, J={j:.1f}"

    # ── 成交量 ───────────────────────────
    if "vol_ma20" in df.columns and last["vol_ma20"] > 0:
        vol_ratio = last["volume"] / last["vol_ma20"]
        if vol_ratio > 1.5 and last["close"] > last["open"]:
            score += 10
            signals["成交量"] = f"放量上涨（{vol_ratio:.1f}倍均量）"
        elif vol_ratio > 1.5 and last["close"] < last["open"]:
            score -= 10
            signals["成交量"] = f"放量下跌（{vol_ratio:.1f}倍均量）"
        elif vol_ratio < 0.5:
            signals["成交量"] = f"缩量（{vol_ratio:.1f}倍均量），观望情绪较浓"
        else:
            signals["成交量"] = f"量能正常（{vol_ratio:.1f}倍均量）"

    # ── 短期趋势（5日涨幅） ───────────────
    if len(prev5) >= 5:
        five_day_change = (close - prev5.iloc[0]["close"]) / prev5.iloc[0]["close"] * 100
        signals["短期走势"] = f"近5日涨幅 {five_day_change:+.2f}%"
        score += min(max(five_day_change * 2, -15), 15)

    # ── 支撑与阻力位 ─────────────────────
    # 取近 60 日极值
    recent = df.tail(60)
    lows = recent["low"].nsmallest(3).values
    highs = recent["high"].nlargest(3).values
    support = sorted(set([round(v, 2) for v in lows if v < close]))[-3:]
    resistance = sorted(set([round(v, 2) for v in highs if v > close]))[:3]

    # ── 综合判断 ─────────────────────────
    score = max(min(score, 100), -100)

    if score >= 50:
        trend = "强势上涨"
        short_bias = "偏多"
    elif score >= 20:
        trend = "温和上涨"
        short_bias = "偏多"
    elif score >= -20:
        trend = "震荡"
        short_bias = "中性"
    elif score >= -50:
        trend = "温和下跌"
        short_bias = "偏空"
    else:
        trend = "强势下跌"
        short_bias = "偏空"

    # ── 生成摘要 ─────────────────────────
    signal_texts = "\n".join([f"  · {k}：{v}" for k, v in signals.items()])
    summary = (
        f"【{name or code}】当前价格 {close:.2f}，技术评分 {score:+.0f}/100，综合判断：{trend}。\n"
        f"技术信号概要：\n{signal_texts}\n"
    )
    if support:
        summary += f"近期支撑参考：{' / '.join(str(v) for v in support[-2:])}\n"
    if resistance:
        summary += f"近期阻力参考：{' / '.join(str(v) for v in resistance[:2])}\n"
    summary += "注意：以上分析仅基于历史数据，不构成投资建议。"

    return PredictResult(
        code=code,
        name=name,
        trend=trend,
        trend_score=score,
        support_levels=list(support),
        resistance_levels=list(resistance),
        signals=signals,
        short_term_bias=short_bias,
        summary=summary,
    )
