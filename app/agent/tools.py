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
