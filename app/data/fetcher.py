"""A 股 / 港股历史行情数据抓取 —— 基于 akshare"""
import logging
import threading
import time
from datetime import datetime
from typing import Optional

import pandas as pd
import akshare as ak

logger = logging.getLogger(__name__)

_stock_list_lock = threading.Lock()
_a_cache: Optional[pd.DataFrame] = None
_hk_cache: Optional[pd.DataFrame] = None
_a_ts: float = 0.0
_hk_ts: float = 0.0
_CACHE_TTL = 3600  # 1 hour


def _norm_date(d: str) -> str:
    """统一转为 YYYYMMDD 格式"""
    s = d.strip()
    if len(s) == 10 and s[4] == "-":
        return s.replace("-", "")
    return s[:8]


def _is_hk_stock(code: str) -> bool:
    """判断是否为港股代码：港股代码为 4-5 位数字（如 06809、00001），A 股为 6 位"""
    return len(code.strip()) <= 5


def _sina_symbol(code: str) -> str:
    """6 位 A 股代码 → 新浪前缀格式，如 603986 → sh603986"""
    code = code.strip().zfill(6)
    prefix = "sh" if code.startswith("6") or code.startswith("9") else "sz"
    return f"{prefix}{code}"


def _hk_symbol(code: str) -> str:
    """港股代码统一补齐为 5 位，如 6809 → 06809"""
    return code.strip().zfill(5)


def get_stock_list() -> pd.DataFrame:
    """获取 A 股 + 港股全量股票列表，返回 DataFrame(code, name, market)。
    A 股和港股各自独立缓存（1 小时 TTL），某一方失败不影响另一方，
    且下次调用会自动重试失败的市场。"""
    global _a_cache, _hk_cache, _a_ts, _hk_ts
    now = time.time()
    with _stock_list_lock:
        frames = []

        # A 股：仅在缓存过期或从未成功时重新获取
        if _a_cache is None or (now - _a_ts) >= _CACHE_TTL:
            try:
                df_a = ak.stock_info_a_code_name()
                df_a.columns = ["code", "name"]
                df_a["code"] = df_a["code"].astype(str).str.zfill(6)
                df_a["market"] = "A股"
                _a_cache = df_a
                _a_ts = now
            except Exception as e:
                logger.error(f"获取A股列表失败: {e}")
        if _a_cache is not None:
            frames.append(_a_cache)

        # 港股：同上
        if _hk_cache is None or (now - _hk_ts) >= _CACHE_TTL:
            try:
                df_hk = ak.stock_hk_spot()
                df_hk = df_hk[["代码", "中文名称"]].copy()
                df_hk.columns = ["code", "name"]
                df_hk["market"] = "港股"
                _hk_cache = df_hk
                _hk_ts = now
            except Exception as e:
                logger.error(f"获取港股列表失败: {e}")
        if _hk_cache is not None:
            frames.append(_hk_cache)

        if frames:
            return pd.concat(frames, ignore_index=True)
        return pd.DataFrame(columns=["code", "name", "market"])


def invalidate_stock_list_cache():
    """强制清除股票列表缓存（供测试或手动刷新使用）。"""
    global _a_cache, _hk_cache, _a_ts, _hk_ts
    with _stock_list_lock:
        _a_cache = _hk_cache = None
        _a_ts = _hk_ts = 0.0


def _fetch_hk_daily(
    symbol: str,
    start_date: str,
    end_date: str,
    adjust: str,
) -> pd.DataFrame:
    """获取港股日线数据，优先东方财富，失败时降级为新浪数据源"""
    hk_sym = _hk_symbol(symbol)

    # 优先：东方财富（支持日期范围）
    try:
        df = ak.stock_hk_hist(
            symbol=hk_sym,
            period="daily",
            start_date=start_date,
            end_date=end_date,
            adjust=adjust if adjust else "",
        )
        if df is not None and not df.empty:
            col_map = {
                "日期": "date", "开盘": "open", "最高": "high",
                "最低": "low", "收盘": "close", "成交量": "volume", "成交额": "amount",
            }
            df = df.rename(columns=col_map)
            keep = [c for c in ["date", "open", "high", "low", "close", "volume", "amount"] if c in df.columns]
            return df[keep].copy()
    except Exception as e:
        logger.warning(f"东方财富港股接口失败，降级为新浪: {e}")

    # 降级：新浪（返回近期数据，无日期范围参数）
    try:
        df = ak.stock_hk_daily(symbol=hk_sym, adjust=adjust if adjust else "")
        if df is not None and not df.empty:
            # 按日期范围过滤
            df["date"] = pd.to_datetime(df["date"])
            start_dt = pd.to_datetime(start_date)
            end_dt = pd.to_datetime(end_date)
            df = df[(df["date"] >= start_dt) & (df["date"] <= end_dt)]
            keep = [c for c in ["date", "open", "high", "low", "close", "volume", "amount"] if c in df.columns]
            return df[keep].copy()
    except Exception as e:
        logger.error(f"新浪港股接口也失败: {e}")

    return pd.DataFrame()


def fetch_daily_data(
    symbol: str,
    start_date: str = "20200101",
    end_date: Optional[str] = None,
    adjust: str = "qfq",
) -> pd.DataFrame:
    """
    获取单只股票日线行情，自动识别 A 股或港股。

    Parameters
    ----------
    symbol    : A 股 6 位代码（如 "600519"）或港股 4-5 位代码（如 "06809"）
    start_date: 开始日期 "YYYYMMDD" 或 "YYYY-MM-DD"
    end_date  : 结束日期，默认今天
    adjust    : 复权类型 qfq(前复权) / hfq(后复权) / "" (不复权)

    Returns
    -------
    DataFrame，列：date, open, high, low, close, volume, amount, pct_change
    """
    start_date = _norm_date(start_date)
    if end_date is None:
        end_date = datetime.today().strftime("%Y%m%d")
    else:
        end_date = _norm_date(end_date)

    if _is_hk_stock(symbol):
        df = _fetch_hk_daily(symbol, start_date, end_date, adjust)
    else:
        sina_sym = _sina_symbol(symbol)
        try:
            df = ak.stock_zh_a_daily(
                symbol=sina_sym,
                start_date=start_date,
                end_date=end_date,
                adjust=adjust if adjust else None,
            )
        except Exception as e:
            logger.error(f"抓取 {symbol} 数据失败: {e}")
            return pd.DataFrame()

    if df is None or df.empty:
        return pd.DataFrame()

    # 列名已为英文，保留所需列
    keep = [c for c in ["date", "open", "high", "low", "close", "volume", "amount"] if c in df.columns]
    df = df[keep].copy()

    df["date"] = pd.to_datetime(df["date"])
    for col in ["open", "high", "low", "close", "volume", "amount"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.sort_values("date").reset_index(drop=True)

    # 计算涨跌幅
    df["pct_change"] = df["close"].pct_change() * 100
    df["pct_change"] = df["pct_change"].round(2)

    df["code"] = symbol
    return df


def fetch_realtime_quote(symbol: str) -> dict:
    """获取实时行情（仅参考，不用于交易）"""
    try:
        sina_sym = _sina_symbol(symbol)
        df = ak.stock_bid_ask_em(symbol=symbol)
        if df is None or df.empty:
            return {}
        price_row = df[df["item"] == "最新"]
        if price_row.empty:
            return {}
        return {
            "code": symbol,
            "price": float(price_row["value"].iloc[0]),
            "pct_change": 0.0,
            "volume": 0.0,
        }
    except Exception as e:
        logger.error(f"实时行情获取失败: {e}")
        return {}
