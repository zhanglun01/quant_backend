"""Claude tool 定义与执行分发"""
from __future__ import annotations
import threading
from typing import Any, Dict, Callable
import pandas as pd

from app.data.fetcher import fetch_daily_data, get_stock_list as _raw_get_stock_list
from app.config import DEFAULT_START_DATE

# ── 日线数据内存缓存 ──────────────────────────────────────────────
_data_cache: Dict[str, pd.DataFrame] = {}
_cache_lock = threading.Lock()


def _get_cached_data(symbol: str) -> pd.DataFrame:
    with _cache_lock:
        if symbol not in _data_cache:
            _data_cache[symbol] = fetch_daily_data(symbol, DEFAULT_START_DATE)
        return _data_cache[symbol]


def clear_cache():
    with _cache_lock:
        _data_cache.clear()


# ── Claude Tool Schemas ───────────────────────────────────────────
TOOLS = [
    {
        "name": "get_stock_list",
        "description": "获取股票列表。market='A' 返回A股，'HK' 返回港股，'all' 返回全部。",
        "input_schema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["A", "HK", "all"],
                           "description": "市场类型"},
            },
            "required": ["market"],
        },
    },
    {
        "name": "screen_stocks",
        "description": "对股票列表做基本面+技术面筛选，返回按综合评分排序的候选股票列表。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbols": {
                    "type": "array", "items": {"type": "string"},
                    "description": "待筛选的股票代码列表",
                },
                "criteria": {
                    "type": "object",
                    "description": "筛选条件，字段参见 ScreenCriteria。传 {} 使用全部默认值。",
                },
                "top_n": {"type": "integer", "description": "返回前 N 条，默认 50"},
            },
            "required": ["symbols"],
        },
    },
    {
        "name": "run_technical_analysis",
        "description": "对单只股票做技术面综合分析，返回评分、趋势判断和各指标信号。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "run_backtest",
        "description": "对单只股票运行全部7种内置策略回测，返回夏普比率最高的策略结果。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "strategy_type": {
                    "type": "string",
                    "enum": ["ma_cross", "macd", "rsi", "bollinger", "kdj",
                             "vol_ma_cross", "trend_pullback", "best"],
                    "description": "策略类型，传 'best' 自动选最优策略",
                },
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "run_strategy_signals",
        "description": "获取单只股票在指定策略下的当前买卖信号。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "strategy_type": {
                    "type": "string",
                    "enum": ["ma_cross", "macd", "rsi", "bollinger", "kdj",
                             "vol_ma_cross", "trend_pullback"],
                },
            },
            "required": ["symbol", "strategy_type"],
        },
    },
    {
        "name": "run_strategy_consensus",
        "description": "对单只股票同时运行全部7种内置策略，返回每种策略的买卖信号及多空共识评分。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "save_recommendation",
        "description": "将推荐结果存入本地数据库，供后续查询。",
        "input_schema": {
            "type": "object",
            "properties": {
                "code":             {"type": "string"},
                "name":             {"type": "string"},
                "reason":           {"type": "string"},
                "score":            {"type": "number"},
                "signal":           {"type": "string"},
                "backtest_return":  {"type": "number"},
                "consensus":        {"type": "string", "description": "多策略共识标签，如 强烈看涨/看涨/中性/看跌/强烈看跌"},
                "confidence":       {"type": "number", "description": "共识置信度 0~100"},
                "strategy_signals": {"type": "object", "description": "7种策略各自信号，如 {ma_cross: 买入, macd: 无信号, ...}"},
            },
            "required": ["code", "name", "reason", "score"],
        },
    },
    {
        "name": "notify",
        "description": "向用户发送进度通知，在 UI 上实时显示。",
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "level":   {"type": "string", "enum": ["info", "warn", "alert"]},
            },
            "required": ["message"],
        },
    },
    {
        "name": "get_saved_results",
        "description": "读取历史推荐记录。",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "返回条数，默认 20"},
            },
        },
    },
]

# ── 工具分发 ─────────────────────────────────────────────────────
_HANDLERS: Dict[str, Callable] = {}


def _register(name: str):
    def decorator(fn):
        _HANDLERS[name] = fn
        return fn
    return decorator


def execute_tool(name: str, params: dict) -> dict:
    """统一入口，返回 {"ok": bool, "data": Any, "error": str}"""
    handler = _HANDLERS.get(name)
    if not handler:
        return {"ok": False, "data": None, "error": f"Unknown tool: {name}"}
    try:
        data = handler(**params)
        return {"ok": True, "data": data, "error": ""}
    except Exception as e:
        return {"ok": False, "data": None, "error": str(e)}


# ── 各 Handler 在后续 Tasks 中注册 ───────────────────────────────


@_register("get_stock_list")
def _get_stock_list(market: str = "A") -> list:
    df = _raw_get_stock_list()
    if df.empty:
        return []
    if market == "A":
        df = df[df["market"] == "A股"]
    elif market == "HK":
        df = df[df["market"] == "港股"]
    elif market == "all":
        pass  # return all, no filter
    else:
        raise ValueError(f"Unsupported market value: {market!r}")
    return df[["code", "name", "market"]].to_dict("records")


@_register("screen_stocks")
def _screen_stocks(symbols: list, criteria: dict = None, top_n: int = 50) -> list:
    if not symbols:
        return []

    import akshare as ak
    from app.agent.screener import ScreenCriteria, fundamental_filter, technical_filter, score_stocks

    sc = ScreenCriteria.from_dict(criteria or {})

    # Step 1：抓取实时行情，做基本面筛选
    try:
        df_spot = ak.stock_zh_a_spot_em().copy()
    except Exception as e:
        raise RuntimeError(f"Failed to fetch spot data: {e}") from e

    # 只处理请求的 symbols
    df_spot["_code"] = df_spot["代码"].astype(str).str.strip()
    df_spot = df_spot[df_spot["_code"].isin(symbols)]

    passed_codes = fundamental_filter(df_spot, sc)
    if not passed_codes:
        return []

    # Step 2：技术面筛选
    candidates = []
    name_map = dict(zip(df_spot["_code"], df_spot["名称"]))
    for code in passed_codes:
        df_daily = _get_cached_data(code)
        if df_daily.empty or len(df_daily) < 30:
            continue
        tech_ok, tech_info = technical_filter(df_daily, sc)
        if tech_ok:
            candidates.append({
                "code": code,
                "name": name_map.get(code, ""),
                "tech_info": tech_info,
            })

    # Step 3：评分排序
    scored = score_stocks(candidates, sc)
    return scored[:top_n]


@_register("run_technical_analysis")
def _run_technical_analysis(symbol: str) -> dict:
    from app.core.predictor import analyze
    df = _get_cached_data(symbol)
    if df.empty:
        return {"trend": "未知", "trend_score": 0, "signals": {},
                "summary": f"无法获取 {symbol} 的数据。"}
    result = analyze(df, code=symbol)
    return {
        "trend":             result.trend,
        "trend_score":       result.trend_score,
        "short_term_bias":   result.short_term_bias,
        "support_levels":    result.support_levels,
        "resistance_levels": result.resistance_levels,
        "signals":           result.signals,
        "summary":           result.summary,
        "disclaimer":        result.disclaimer,
    }


@_register("run_backtest")
def _run_backtest(symbol: str, strategy_type: str = "best") -> dict:
    from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
    from app.core.backtest import run_backtest

    df = _get_cached_data(symbol)
    if df.empty or len(df) < 60:
        return {"strategy_type": strategy_type, "sharpe_ratio": 0.0,
                "total_return": 0.0, "win_rate": 0.0, "error": "数据不足"}

    strategies_to_run = (
        list(STRATEGY_REGISTRY.keys()) if strategy_type == "best" else [strategy_type]
    )

    best_result = None
    best_strategy = strategy_type

    for stype in strategies_to_run:
        cfg = StrategyConfig(
            name=STRATEGY_REGISTRY[stype][0],
            strategy_type=stype,
            params=DEFAULT_PARAMS.get(stype, {}),
        )
        try:
            strategy = build_strategy(cfg)
            bt = run_backtest(strategy, df)
        except Exception:
            continue

        if best_result is None or (
            # 优先选有实际交易的策略；同为有交易时取夏普最高
            (bt.total_trades > 0 and best_result.total_trades == 0) or
            (bt.total_trades > 0 and bt.sharpe_ratio > best_result.sharpe_ratio)
        ):
            best_result = bt
            best_strategy = stype

    if best_result is None:
        return {
            "strategy_type": strategy_type,
            "sharpe_ratio": 0.0,
            "total_return": 0.0,
            "win_rate": 0.0,
            "error": "策略执行失败",
        }

    return {
        "strategy_type":      best_strategy,
        "total_return":       round(best_result.total_return * 100, 2),
        "annualized_return":  round(best_result.annualized_return * 100, 2),
        "max_drawdown":       round(best_result.max_drawdown * 100, 2),
        "sharpe_ratio":       round(best_result.sharpe_ratio, 3),
        "win_rate":           round(best_result.win_rate * 100, 2),
        "total_trades":       best_result.total_trades,
    }


@_register("run_strategy_signals")
def _run_strategy_signals(symbol: str, strategy_type: str) -> dict:
    from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
    df = _get_cached_data(symbol)
    if df.empty or len(df) < 30:
        return {"symbol": symbol, "signal": "无信号", "reason": "数据不足"}

    cfg = StrategyConfig(
        name=STRATEGY_REGISTRY[strategy_type][0],
        strategy_type=strategy_type,
        params=DEFAULT_PARAMS.get(strategy_type, {}),
    )
    strategy = build_strategy(cfg)
    df_out = strategy.run(df)
    sig_state = df_out["signal"].replace(0, float("nan")).ffill().fillna(0)
    last_signal = int(sig_state.iloc[-1])
    signal_map = {1: "买入", -1: "卖出", 0: "无信号"}
    return {
        "symbol":        symbol,
        "strategy_type": strategy_type,
        "signal":        signal_map.get(last_signal, "无信号"),
        "latest_close":  round(float(df["close"].iloc[-1]), 2),
    }


@_register("run_strategy_consensus")
def _run_strategy_consensus(symbol: str) -> dict:
    from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
    df = _get_cached_data(symbol)
    if df.empty or len(df) < 30:
        return {"symbol": symbol, "error": "数据不足", "consensus": "中性", "confidence": 0.0,
                "buy_count": 0, "sell_count": 0, "neutral_count": 0, "signals": {}}

    latest_close = round(float(df["close"].iloc[-1]), 2)
    signal_map = {1: "买入", -1: "卖出", 0: "无信号"}
    signals = {}
    buy_count = sell_count = neutral_count = 0

    for stype, (sname, _) in STRATEGY_REGISTRY.items():
        try:
            cfg = StrategyConfig(
                name=sname,
                strategy_type=stype,
                params=DEFAULT_PARAMS.get(stype, {}),
            )
            strategy = build_strategy(cfg)
            df_out = strategy.run(df)
            # forward-fill: strategies emit events only on crossover day (1/-1);
            # ffill gives the current position state rather than "no event today" (0)
            sig_state = df_out["signal"].replace(0, float("nan")).ffill().fillna(0)
            last = int(sig_state.iloc[-1])
        except Exception:
            last = 0
        label = signal_map.get(last, "无信号")
        signals[stype] = label
        if last == 1:
            buy_count += 1
        elif last == -1:
            sell_count += 1
        else:
            neutral_count += 1

    total = len(STRATEGY_REGISTRY)
    if buy_count >= 5:
        consensus, confidence = "强烈看涨", round(buy_count / total * 100, 1)
    elif buy_count >= 4:
        consensus, confidence = "看涨", round(buy_count / total * 100, 1)
    elif sell_count >= 5:
        consensus, confidence = "强烈看跌", round(sell_count / total * 100, 1)
    elif sell_count >= 4:
        consensus, confidence = "看跌", round(sell_count / total * 100, 1)
    else:
        consensus, confidence = "中性", 0.0

    return {
        "symbol":        symbol,
        "latest_close":  latest_close,
        "signals":       signals,
        "buy_count":     buy_count,
        "sell_count":    sell_count,
        "neutral_count": neutral_count,
        "consensus":     consensus,
        "confidence":    confidence,
    }


@_register("save_recommendation")
def _save_recommendation(code: str, name: str, reason: str, score: float,
                          signal: str = "", backtest_return: float = 0.0,
                          consensus: str = "", confidence: float = 0.0,
                          strategy_signals: dict = None) -> dict:
    from app.data.storage import save_recommendation, init_db
    init_db()  # needed for test isolation: ensures schema exists under patched DB_PATH
    return save_recommendation(code, name, reason, score, signal, backtest_return,
                               consensus, confidence, strategy_signals)


@_register("get_saved_results")
def _get_saved_results(limit: int = 20) -> list:
    from app.data.storage import get_recommendations, init_db
    init_db()  # needed for test isolation: ensures schema exists under patched DB_PATH
    return get_recommendations(limit)


@_register("notify")
def _notify(message: str, level: str = "info") -> dict:
    # 实际通知由 AgentRunner 在 tool_use 阶段拦截并 emit 到 UI
    # 这里仅返回成功，避免 Claude 收到 error
    return {"notified": True, "message": message}


def get_openai_tools() -> list:
    """将 Anthropic tool schema 转为 OpenAI function calling 格式"""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            },
        }
        for t in TOOLS
    ]
