"""真实交易风控 + 通知执行"""
from __future__ import annotations

import logging
import math
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import pyperclip
try:
    from plyer import notification as plyer_notification
    _PLYER_OK = True
except Exception:
    _PLYER_OK = False

try:
    import akshare as ak
except Exception:
    ak = None

from app.data import storage

logger = logging.getLogger(__name__)

# 港股每手缓存（当日有效）
_hk_lot_cache: dict[str, int] = {}
_hk_lot_cache_date: Optional[str] = None


def get_hk_lot_size(code: str) -> int:
    """查询港股每手股数，失败时返回默认值 100"""
    global _hk_lot_cache, _hk_lot_cache_date
    today = datetime.now().strftime("%Y-%m-%d")
    if _hk_lot_cache_date != today:
        _hk_lot_cache = {}
        _hk_lot_cache_date = today

    if code in _hk_lot_cache:
        return _hk_lot_cache[code]

    try:
        df = ak.stock_hk_spot()
        # 规范化代码，akshare 返回列通常包含 'symbol' 和 'lot_size' 或类似字段
        row = df[df["symbol"].astype(str).str.zfill(5) == code.lstrip("0").zfill(5)]
        if not row.empty:
            lot = int(row.iloc[0].get("lot_size", 100))
            _hk_lot_cache[code] = lot
            return lot
    except Exception as e:
        logger.warning(f"get_hk_lot_size({code}) failed: {e}")

    _hk_lot_cache[code] = 100
    return 100


@dataclass
class OrderRequest:
    code: str
    direction: str          # 'buy' / 'sell'
    last_price: float
    strategy: str
    signal_reason: str
    market: str             # 'A' / 'HK'
    shares: int = 0         # 由 RealTrader.suggest_shares 填充


@dataclass
class ValidationResult:
    passed: bool
    reason: str = ""        # 拦截原因（failed 时展示红色）
    warning: str = ""       # 非时段等警告（橙色，不拦截）
    shares: int = 0
    est_amount: float = 0.0


class RealTrader:
    """风控校验 + 委托记录"""

    def suggest_shares(
        self,
        code: str,
        price: float,
        market: str,
        max_amount: float,
    ) -> int:
        """计算建议下单数量（取整到最小下单单位）"""
        if price <= 0 or max_amount <= 0:
            return 0

        if market == "HK":
            lot = get_hk_lot_size(code)
        else:
            lot = 100  # A 股最小单位

        max_shares = math.floor(max_amount / price / lot) * lot
        return max(0, max_shares)

    def validate_order(
        self,
        req: OrderRequest,
        max_amount_cny: float,
        max_amount_hkd: float,
        max_daily: int,
    ) -> ValidationResult:
        """执行所有风控校验，返回 ValidationResult"""
        max_amount = max_amount_hkd if req.market == "HK" else max_amount_cny

        # 1. 计算建议数量
        shares = self.suggest_shares(req.code, req.last_price, req.market, max_amount)
        if shares <= 0:
            return ValidationResult(
                passed=False,
                reason=f"建议数量为 0（单价 {req.last_price:.2f} 超出单笔上限）",
            )

        est_amount = shares * req.last_price

        # 2. 金额校验
        if est_amount > max_amount:
            currency = "HKD" if req.market == "HK" else "CNY"
            return ValidationResult(
                passed=False,
                reason=f"预估金额 {est_amount:,.0f} {currency} 超出单笔上限 {max_amount:,.0f}",
            )

        # 3. 每日次数校验
        today_count = self._count_today_orders()
        if today_count >= max_daily:
            return ValidationResult(
                passed=False,
                reason=f"今日已下单 {today_count} 次，达到每日上限 {max_daily} 次",
            )

        # 4. 冷却期校验
        ok, cooldown_msg = self._check_cooldown(req.code)
        if not ok:
            return ValidationResult(passed=False, reason=cooldown_msg)

        # 5. 交易时段（橙色警告，不强制拦截）
        in_hours, hours_msg = self._check_trading_hours(req.market)
        warning = "" if in_hours else f"⚠️ {hours_msg}（广发支持盘前委托）"

        return ValidationResult(
            passed=True,
            warning=warning,
            shares=shares,
            est_amount=est_amount,
        )

    def record_order(self, req: OrderRequest, shares: int, est_amount: float):
        """写入 real_orders 表"""
        storage.save_real_order({
            "code": req.code,
            "direction": req.direction,
            "shares": shares,
            "ref_price": req.last_price,
            "est_amount": est_amount,
            "strategy": req.strategy,
            "signal_reason": req.signal_reason,
            "status": "pending_manual",
            "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "market": req.market,
        })

    # ── 内部辅助 ──────────────────────────────────────────────────────────────

    def _check_trading_hours(self, market: str) -> tuple[bool, str]:
        now = datetime.now()
        h, m = now.hour, now.minute
        t = h * 60 + m
        if market == "HK":
            morning = (9 * 60 + 30 <= t <= 12 * 60)
            afternoon = (13 * 60 <= t <= 16 * 60)
        else:
            morning = (9 * 60 + 30 <= t <= 11 * 60 + 30)
            afternoon = (13 * 60 <= t <= 15 * 60)
        if morning or afternoon:
            return True, ""
        return False, "当前非交易时段"

    def _check_cooldown(self, code: str, minutes: int = 30) -> tuple[bool, str]:
        """检查同标的冷却期（查最近一条真实委托记录）"""
        df = storage.load_real_orders(limit=50)
        if df.empty:
            return True, ""
        recent = df[df["code"] == code]
        if recent.empty:
            return True, ""
        last_time_str = recent.iloc[0]["create_time"]
        try:
            last_time = datetime.strptime(last_time_str, "%Y-%m-%d %H:%M:%S")
            if datetime.now() - last_time < timedelta(minutes=minutes):
                remaining = minutes - int((datetime.now() - last_time).total_seconds() / 60)
                return False, f"{code} 冷却期内，还需等待约 {remaining} 分钟"
        except Exception:
            pass
        return True, ""

    def _count_today_orders(self) -> int:
        today = datetime.now().strftime("%Y-%m-%d")
        df = storage.load_real_orders(limit=100)
        if df.empty:
            return 0
        return int((df["create_time"].str.startswith(today)).sum())


class TradeNotifier:
    """确认后执行：通知 + 剪贴板 + 打开广发"""

    GF_URL = "https://www.gf.com.cn"

    def notify_and_open(
        self,
        req: OrderRequest,
        shares: int,
        est_amount: float,
    ) -> str:
        """
        1. 发送系统通知
        2. 复制股票代码到剪贴板
        3. 打开广发官网
        返回操作日志字符串。
        """
        direction_text = "买入" if req.direction == "buy" else "卖出"
        currency = "HKD" if req.market == "HK" else "CNY"
        title = f"{direction_text} {req.code}"
        msg = f"{shares}股 · 参考价 {req.last_price:.2f} {currency} · 预估 {est_amount:,.0f}"

        # 1. 系统通知
        if _PLYER_OK:
            try:
                plyer_notification.notify(
                    title=title,
                    message=msg,
                    app_name="quant-analyzer",
                    timeout=10,
                )
            except Exception as e:
                logger.warning(f"plyer notification failed: {e}")
        else:
            logger.info(f"plyer not available, skipping notification: {title} {msg}")

        # 2. 剪贴板
        try:
            pyperclip.copy(req.code)
            clipboard_ok = True
        except Exception as e:
            logger.warning(f"pyperclip copy failed: {e}")
            clipboard_ok = False

        # 3. 打开广发
        webbrowser.open(self.GF_URL)

        # 构建日志
        now = datetime.now().strftime("%H:%M:%S")
        lines = [
            f"[{now}] 已发送通知：{direction_text} {req.code} · {shares}股 · {req.last_price:.2f}",
        ]
        if clipboard_ok:
            lines.append(f"[{now}] 股票代码 {req.code} 已复制到剪贴板，广发官网已打开")
        else:
            lines.append(f"[{now}] 广发官网已打开（剪贴板复制失败，请手动输入代码）")
        return "\n".join(lines)
