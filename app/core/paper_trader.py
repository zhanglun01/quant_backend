"""模拟交易引擎 —— 账户、持仓、下单逻辑"""
import math
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import pandas as pd

from app.config import DEFAULT_COMMISSION, DEFAULT_SLIPPAGE
from app.data import storage

logger = logging.getLogger(__name__)

DEFAULT_INITIAL_BALANCE = 100_000.0


@dataclass
class PaperOrder:
    code: str
    direction: str          # 'buy' / 'sell'
    shares: int
    order_price: float
    fill_price: float
    commission: float
    status: str             # 'filled' / 'cancelled'
    strategy: str
    signal_reason: str
    create_time: str
    fill_time: str


class PaperAccount:
    """
    内存中的模拟账户，操作后自动同步到 SQLite。
    所有价格以收盘价模拟，买卖时加/减滑点。
    """

    def __init__(self, initial_balance: float = DEFAULT_INITIAL_BALANCE):
        data = storage.load_paper_account()
        if data:
            self.balance: float = data["balance"]
            self.initial: float = data["initial"]
        else:
            self.balance = initial_balance
            self.initial = initial_balance
            storage.save_paper_account(self.balance, self.initial)

        # 内存持仓: {code: {shares, avg_price, cost}}
        self._positions: dict = {}
        df = storage.load_paper_positions()
        for _, row in df.iterrows():
            self._positions[row["code"]] = {
                "shares": int(row["shares"]),
                "avg_price": float(row["avg_price"]),
                "cost": float(row["cost"]),
            }

    # ── 查询 ─────────────────────────────────────────────────────────────────

    def get_position(self, code: str) -> Optional[dict]:
        """返回持仓 dict {shares, avg_price, cost}，无持仓返回 None"""
        return self._positions.get(code)

    def get_total_asset(self, prices: dict) -> float:
        """总资产 = 可用资金 + 所有持仓市值"""
        mv = sum(
            pos["shares"] * prices.get(code, pos["avg_price"])
            for code, pos in self._positions.items()
        )
        return self.balance + mv

    def all_positions(self) -> dict:
        """返回全部持仓字典的拷贝"""
        return dict(self._positions)

    # ── 下单 ─────────────────────────────────────────────────────────────────

    def place_buy(
        self,
        code: str,
        price: float,
        commission_rate: float = DEFAULT_COMMISSION,
        slippage: float = DEFAULT_SLIPPAGE,
        strategy: str = "",
        signal_reason: str = "买入信号",
    ) -> Optional[PaperOrder]:
        """
        模拟买入。
        买入数量 = floor(可用资金 × 0.95 / fill_price / 100) × 100
        返回 PaperOrder（成功）或 None（余额不足）。
        """
        fill_price = price * (1 + slippage)
        # 按可用资金 95% 计算最大可买手数
        max_shares = math.floor(self.balance * 0.95 / fill_price / 100) * 100
        if max_shares <= 0:
            logger.warning(f"余额不足，无法买入 {code}，当前余额 {self.balance:.2f}")
            return None

        shares = max_shares
        cost = fill_price * shares
        commission = cost * commission_rate
        total_cost = cost + commission

        if total_cost > self.balance:
            logger.warning(f"资金不足以支付手续费，{code} 买入取消")
            return None

        # 更新账户
        self.balance -= total_cost

        pos = self._positions.get(code)
        if pos:
            new_shares = pos["shares"] + shares
            new_cost = pos["cost"] + total_cost
            new_avg = new_cost / new_shares
            self._positions[code] = {
                "shares": new_shares,
                "avg_price": new_avg,
                "cost": new_cost,
            }
        else:
            self._positions[code] = {
                "shares": shares,
                "avg_price": fill_price,
                "cost": total_cost,
            }

        # 持久化
        p = self._positions[code]
        storage.save_paper_position(code, p["shares"], p["avg_price"], p["cost"])
        storage.save_paper_account(self.balance, self.initial)

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        order = PaperOrder(
            code=code,
            direction="buy",
            shares=shares,
            order_price=price,
            fill_price=fill_price,
            commission=commission,
            status="filled",
            strategy=strategy,
            signal_reason=signal_reason,
            create_time=now,
            fill_time=now,
        )
        storage.save_paper_order(order.__dict__)
        return order

    def place_sell(
        self,
        code: str,
        price: float,
        commission_rate: float = DEFAULT_COMMISSION,
        slippage: float = DEFAULT_SLIPPAGE,
        strategy: str = "",
        signal_reason: str = "卖出信号",
    ) -> Optional[PaperOrder]:
        """
        模拟卖出全部持仓。
        返回 PaperOrder（成功）或 None（无持仓）。
        """
        pos = self._positions.get(code)
        if not pos or pos["shares"] <= 0:
            logger.warning(f"无 {code} 持仓，无法卖出")
            return None

        fill_price = price * (1 - slippage)
        shares = pos["shares"]
        proceeds = fill_price * shares
        commission = proceeds * commission_rate
        net_proceeds = proceeds - commission

        # 更新账户
        self.balance += net_proceeds
        del self._positions[code]

        # 持久化
        storage.delete_paper_position(code)
        storage.save_paper_account(self.balance, self.initial)

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        order = PaperOrder(
            code=code,
            direction="sell",
            shares=shares,
            order_price=price,
            fill_price=fill_price,
            commission=commission,
            status="filled",
            strategy=strategy,
            signal_reason=signal_reason,
            create_time=now,
            fill_time=now,
        )
        storage.save_paper_order(order.__dict__)
        return order

    def reset(self, initial_balance: float = DEFAULT_INITIAL_BALANCE):
        """清空账户恢复初始状态"""
        self.balance = initial_balance
        self.initial = initial_balance
        self._positions.clear()

        # 清除 DB 中持仓和账户记录
        from app.config import DB_PATH
        import sqlite3
        conn = sqlite3.connect(DB_PATH)
        conn.execute("DELETE FROM paper_positions")
        conn.commit()
        conn.close()

        storage.save_paper_account(self.balance, self.initial)


# ── 全局账户单例 ──────────────────────────────────────────────────────────────
_account: Optional[PaperAccount] = None


def get_account() -> PaperAccount:
    global _account
    if _account is None:
        _account = PaperAccount()
    return _account


# ── 信号检测 ──────────────────────────────────────────────────────────────────

def check_latest_signal(
    strategy,
    df: pd.DataFrame,
    position: Optional[dict] = None,
) -> tuple:
    """
    运行策略，检测最新一根 K 线信号，同时检查止盈/止损。

    Parameters
    ----------
    strategy : BaseStrategy 实例
    df       : 包含 OHLCV 的 DataFrame
    position : 当前持仓 dict {shares, avg_price, cost}，无持仓传 None

    Returns
    -------
    (signal, reason)
      signal: 1=买入  -1=卖出  0=无信号
      reason: 描述字符串
    """
    if df is None or df.empty:
        return 0, "无数据"

    try:
        result_df = strategy.run(df)
    except Exception as e:
        logger.error(f"策略运行失败: {e}")
        return 0, f"策略异常: {e}"

    last_signal = int(result_df["signal"].iloc[-1])
    last_close = float(df["close"].iloc[-1])

    # 先检查止盈/止损（优先级高于策略信号）
    if position and position["shares"] > 0:
        avg_price = position["avg_price"]
        cfg = strategy.config
        pct = (last_close - avg_price) / avg_price

        if cfg.stop_loss > 0 and pct <= -cfg.stop_loss:
            return -1, f"触发止损（当前亏损 {pct*100:.1f}%，阈值 -{cfg.stop_loss*100:.0f}%）"
        if cfg.take_profit > 0 and pct >= cfg.take_profit:
            return -1, f"触发止盈（当前盈利 {pct*100:.1f}%，阈值 +{cfg.take_profit*100:.0f}%）"

    if last_signal == 1:
        return 1, _describe_buy_signal(strategy, result_df)
    elif last_signal == -1:
        return -1, _describe_sell_signal(strategy, result_df)
    else:
        return 0, "无交易信号"


def _describe_buy_signal(strategy, df: pd.DataFrame) -> str:
    st = strategy.config.strategy_type
    last = df.iloc[-1]
    if st == "ma_cross":
        return "MA 金叉买入信号"
    elif st == "macd":
        return "MACD DIF 上穿 DEA"
    elif st == "rsi":
        rsi_col = next((c for c in df.columns if c.startswith("rsi")), None)
        rsi_val = f"{last[rsi_col]:.1f}" if rsi_col else "N/A"
        return f"RSI 从超卖区回升（RSI={rsi_val}）"
    elif st == "bollinger":
        return "价格触及布林下轨买入"
    elif st == "kdj":
        return "KDJ K 上穿 D（超卖区）"
    elif st == "trend_pullback":
        return "趋势回调买入（MA斜率向上，RSI回升）"
    elif st == "vol_ma_cross":
        return "量价均线金叉+放量确认"
    return "买入信号"


def _describe_sell_signal(strategy, df: pd.DataFrame) -> str:
    st = strategy.config.strategy_type
    last = df.iloc[-1]
    if st == "ma_cross":
        return "MA 死叉卖出信号"
    elif st == "macd":
        return "MACD DIF 下穿 DEA"
    elif st == "rsi":
        rsi_col = next((c for c in df.columns if c.startswith("rsi")), None)
        rsi_val = f"{last[rsi_col]:.1f}" if rsi_col else "N/A"
        return f"RSI 从超买区回落（RSI={rsi_val}）"
    elif st == "bollinger":
        return "价格触及布林上轨卖出"
    elif st == "kdj":
        return "KDJ K 下穿 D（超买区）"
    elif st == "trend_pullback":
        return "趋势回调卖出（RSI超买或MA下行）"
    elif st == "vol_ma_cross":
        return "量价均线死叉卖出"
    return "卖出信号"
