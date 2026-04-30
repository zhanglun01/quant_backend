"""
回测引擎 —— 基于逐日模拟，支持止盈止损、手续费、滑点
"""
from dataclasses import dataclass, field
from typing import List, Optional
import numpy as np
import pandas as pd

from app.config import DEFAULT_INITIAL_CAPITAL, DEFAULT_COMMISSION, DEFAULT_SLIPPAGE
from app.core.strategy import BaseStrategy, StrategyConfig, build_strategy


@dataclass
class Trade:
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    shares: int
    direction: str = "long"
    pnl: float = 0.0
    pnl_pct: float = 0.0
    exit_reason: str = ""


@dataclass
class BacktestResult:
    total_return: float = 0.0          # 总收益率
    annualized_return: float = 0.0     # 年化收益率
    max_drawdown: float = 0.0          # 最大回撤
    sharpe_ratio: float = 0.0          # 夏普比率（无风险利率 3%）
    win_rate: float = 0.0              # 胜率
    profit_factor: float = 0.0         # 盈亏比
    total_trades: int = 0              # 总交易次数
    winning_trades: int = 0
    losing_trades: int = 0
    avg_hold_days: float = 0.0         # 平均持仓天数
    initial_capital: float = DEFAULT_INITIAL_CAPITAL
    final_capital: float = DEFAULT_INITIAL_CAPITAL
    trades: List[Trade] = field(default_factory=list)
    equity_curve: pd.Series = field(default_factory=pd.Series)  # 日期索引的权益曲线
    benchmark_curve: pd.Series = field(default_factory=pd.Series)  # 基准（买入持有）


def run_backtest(
    strategy: BaseStrategy,
    df: pd.DataFrame,
    initial_capital: float = DEFAULT_INITIAL_CAPITAL,
    commission: float = DEFAULT_COMMISSION,
    slippage: float = DEFAULT_SLIPPAGE,
) -> BacktestResult:
    """
    执行回测。

    Parameters
    ----------
    strategy        : 已构建的策略实例
    df              : 包含 OHLCV 的 DataFrame（date, open, high, low, close, volume）
    initial_capital : 初始资金
    commission      : 双边手续费率（单边）
    slippage        : 滑点率（买入时加，卖出时减）
    """
    # 1. 生成信号
    data = strategy.run(df.copy())
    data = data.dropna(subset=["close"]).reset_index(drop=True)

    if data.empty:
        return BacktestResult(initial_capital=initial_capital, final_capital=initial_capital)

    cfg = strategy.config
    cash = initial_capital
    position = 0          # 持有股数
    entry_price = 0.0
    entry_date = None
    entry_idx = -1
    trades: List[Trade] = []
    equity = []

    for i, row in data.iterrows():
        date_str = str(row["date"])[:10]
        close = row["close"]
        signal = row.get("signal", 0)

        # ──── 止盈止损检查（持仓中） ────
        if position > 0:
            pnl_pct = (close - entry_price) / entry_price
            hold_days = i - entry_idx
            exit_reason = None

            if cfg.stop_loss > 0 and pnl_pct <= -cfg.stop_loss:
                exit_reason = "止损"
            elif cfg.take_profit > 0 and pnl_pct >= cfg.take_profit:
                exit_reason = "止盈"
            elif cfg.max_hold_days > 0 and hold_days >= cfg.max_hold_days:
                exit_reason = "超时"
            elif signal == -1:
                exit_reason = "卖出信号"

            if exit_reason:
                sell_price = close * (1 - slippage)
                proceeds = position * sell_price * (1 - commission)
                cash += proceeds
                pnl = proceeds - position * entry_price * (1 + commission)
                trades.append(Trade(
                    entry_date=entry_date,
                    exit_date=date_str,
                    entry_price=entry_price,
                    exit_price=sell_price,
                    shares=position,
                    pnl=pnl,
                    pnl_pct=pnl_pct,
                    exit_reason=exit_reason,
                ))
                position = 0
                entry_price = 0.0
                entry_date = None
                entry_idx = -1

        # ──── 买入 ────
        if signal == 1 and position == 0 and cash > 0:
            buy_price = close * (1 + slippage)
            shares = int(cash * 0.95 / buy_price / 100) * 100  # 按手购买（100股/手）
            if shares > 0:
                cost = shares * buy_price * (1 + commission)
                if cost <= cash:
                    cash -= cost
                    position = shares
                    entry_price = buy_price
                    entry_date = date_str
                    entry_idx = i

        # 当日权益
        equity.append(cash + position * close)

    # 强制平仓（回测结束）
    if position > 0:
        close = data.iloc[-1]["close"]
        sell_price = close * (1 - slippage)
        proceeds = position * sell_price * (1 - commission)
        cash += proceeds
        pnl_pct = (sell_price - entry_price) / entry_price
        pnl = proceeds - position * entry_price * (1 + commission)
        trades.append(Trade(
            entry_date=entry_date,
            exit_date=str(data.iloc[-1]["date"])[:10],
            entry_price=entry_price,
            exit_price=sell_price,
            shares=position,
            pnl=pnl,
            pnl_pct=pnl_pct,
            exit_reason="回测结束",
        ))

    equity_series = pd.Series(equity, index=data["date"].values)
    benchmark_series = (data["close"] / data["close"].iloc[0] * initial_capital).values
    benchmark_series = pd.Series(benchmark_series, index=data["date"].values)

    final_capital = equity[-1] if equity else initial_capital
    total_return = (final_capital - initial_capital) / initial_capital

    # 年化收益率
    n_days = len(data)
    annualized = (1 + total_return) ** (252 / max(n_days, 1)) - 1

    # 最大回撤
    eq = np.array(equity)
    max_dd = 0.0
    if len(eq) > 0:
        peak = eq[0]
        for v in eq:
            if v > peak:
                peak = v
            dd = (peak - v) / peak if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

    # 夏普比率
    daily_returns = pd.Series(equity).pct_change().dropna()
    if daily_returns.std() > 0:
        sharpe = (daily_returns.mean() * 252 - 0.03) / (daily_returns.std() * np.sqrt(252))
    else:
        sharpe = 0.0

    # 胜率 & 盈亏比
    winning = [t for t in trades if t.pnl > 0]
    losing = [t for t in trades if t.pnl <= 0]
    win_rate = len(winning) / len(trades) if trades else 0.0
    avg_win = np.mean([t.pnl for t in winning]) if winning else 0.0
    avg_loss = abs(np.mean([t.pnl for t in losing])) if losing else 1.0
    profit_factor = avg_win / avg_loss if avg_loss > 0 else 0.0

    # 平均持仓天数
    if trades:
        hold_days_list = []
        for t in trades:
            try:
                d1 = pd.to_datetime(t.entry_date)
                d2 = pd.to_datetime(t.exit_date)
                hold_days_list.append((d2 - d1).days)
            except Exception:
                pass
        avg_hold_days = np.mean(hold_days_list) if hold_days_list else 0.0
    else:
        avg_hold_days = 0.0

    return BacktestResult(
        total_return=total_return,
        annualized_return=annualized,
        max_drawdown=max_dd,
        sharpe_ratio=sharpe,
        win_rate=win_rate,
        profit_factor=profit_factor,
        total_trades=len(trades),
        winning_trades=len(winning),
        losing_trades=len(losing),
        avg_hold_days=avg_hold_days,
        initial_capital=initial_capital,
        final_capital=final_capital,
        trades=trades,
        equity_curve=equity_series,
        benchmark_curve=benchmark_series,
    )
