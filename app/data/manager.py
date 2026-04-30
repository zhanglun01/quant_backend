"""数据管理层 —— 协调 fetcher 与 storage"""
import logging
from datetime import datetime, timedelta
from typing import Optional, Callable

import pandas as pd

from app.data import fetcher, storage

logger = logging.getLogger(__name__)


def _to_date(date_str: str):
    """将 'yyyyMMdd' 或 'yyyy-MM-dd' 统一解析为 date 对象"""
    s = date_str.strip()
    if len(s) == 8 and "-" not in s:
        return datetime.strptime(s, "%Y%m%d").date()
    return datetime.strptime(s[:10], "%Y-%m-%d").date()


def _to_yyyymmdd(d) -> str:
    """date / Timestamp → 'yyyyMMdd' 字符串，供 akshare 使用"""
    if hasattr(d, "strftime"):
        return d.strftime("%Y%m%d")
    return str(d).replace("-", "")[:8]


def update_stock_list(progress_cb: Optional[Callable] = None) -> pd.DataFrame:
    """从网络刷新并保存股票列表"""
    if progress_cb:
        progress_cb("正在获取股票列表…")
    df = fetcher.get_stock_list()
    if not df.empty:
        storage.save_stock_list(df)
    return df


def get_stock_list(force_update: bool = False) -> pd.DataFrame:
    """获取股票列表（优先本地缓存）"""
    local = storage.load_stock_list()
    if local.empty or force_update:
        return update_stock_list()
    return local


def update_stock_data(
    code: str,
    start_date: str = "20200101",
    end_date: Optional[str] = None,
    adjust: str = "qfq",
    progress_cb: Optional[Callable] = None,
) -> pd.DataFrame:
    """从网络更新指定股票数据并存储"""
    if progress_cb:
        progress_cb(f"正在抓取 {code} 数据…")
    df = fetcher.fetch_daily_data(code, start_date, end_date, adjust)
    if not df.empty:
        storage.save_daily_data(df)
    return df


def get_stock_data(
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    adjust: str = "qfq",
    auto_fetch: bool = True,
    progress_cb: Optional[Callable] = None,
) -> pd.DataFrame:
    """
    获取股票日线数据。
    若本地无数据且 auto_fetch=True 则自动从网络获取。
    同时检查两个方向的缺口：
      - 向后（历史）：本地最早日期 > 请求起始日期，补充缺失历史段
      - 向前（增量）：本地最新日期 < 今天，补充最新数据
    """
    local = storage.load_daily_data(code, start_date, end_date)

    if local.empty and auto_fetch:
        # 本地完全无数据，全量拉取
        local = update_stock_data(
            code,
            start_date=start_date or "20200101",
            end_date=end_date,
            adjust=adjust,
            progress_cb=progress_cb,
        )
        local = storage.load_daily_data(code, start_date, end_date)

    elif auto_fetch and not local.empty:
        min_date = local["date"].min()
        max_date = local["date"].max()
        today = datetime.today().date()
        need_reload = False

        # ── 向后检查：本地最早日期 晚于 请求起始日期，需补历史数据 ──
        # 加 7 天缓冲，避免节假日/周末造成的 1~5 天边界差触发不必要请求
        if start_date:
            try:
                req_start = _to_date(start_date)
                if min_date.date() > req_start + timedelta(days=7):
                    hist_end = _to_yyyymmdd(min_date.date() - timedelta(days=1))
                    hist_start = _to_yyyymmdd(req_start)
                    if progress_cb:
                        progress_cb(
                            f"补充 {code} 历史数据 "
                            f"{req_start} ~ {min_date.date() - timedelta(1)}…"
                        )
                    hist_df = fetcher.fetch_daily_data(code, hist_start, hist_end, adjust)
                    if not hist_df.empty:
                        storage.save_daily_data(hist_df)
                        need_reload = True
            except Exception as e:
                logger.warning(f"历史数据回填失败: {e}")

        # ── 向前检查：本地最新日期 早于 昨天，需增量更新 ──
        if max_date.date() < today - timedelta(days=1):
            new_start = _to_yyyymmdd(max_date.date() + timedelta(days=1))
            if progress_cb:
                progress_cb(f"增量更新 {code} 从 {max_date.date() + timedelta(1)}…")
            incremental = fetcher.fetch_daily_data(code, new_start, end_date, adjust)
            if not incremental.empty:
                storage.save_daily_data(incremental)
                need_reload = True

        if need_reload:
            local = storage.load_daily_data(code, start_date, end_date)

    return local


def get_data_info(code: str) -> dict:
    """返回本地数据统计信息"""
    min_d, max_d = storage.get_data_range(code)
    local = storage.load_daily_data(code)
    return {
        "code": code,
        "min_date": min_d,
        "max_date": max_d,
        "rows": len(local),
    }


def list_cached_stocks() -> list:
    return storage.list_cached_stocks()
