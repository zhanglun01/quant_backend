"""Tests for RealTrader risk validation and TradeNotifier"""
import pytest
from unittest.mock import patch, MagicMock


@pytest.fixture
def trader():
    from app.core.real_trader import RealTrader
    return RealTrader()


# ─── OrderRequest tests ───────────────────────────────────────────────────────

def test_order_request_fields():
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="06809", direction="buy", last_price=228.0,
        strategy="trend_pullback", signal_reason="RSI超卖回升",
        market="HK",
    )
    assert req.code == "06809"
    assert req.market == "HK"


# ─── suggest_shares tests ─────────────────────────────────────────────────────

def test_suggest_shares_a_stock(trader):
    """A股建议数量应为100的倍数"""
    shares = trader.suggest_shares("000001", 10.0, "A", max_amount=10000)
    assert shares % 100 == 0
    assert shares > 0


def test_suggest_shares_hk_stock(trader):
    """港股建议数量应为每手整数倍"""
    with patch("app.core.real_trader.get_hk_lot_size", return_value=100):
        shares = trader.suggest_shares("06809", 10.0, "HK", max_amount=5000)
    assert shares % 100 == 0


def test_suggest_shares_zero_when_too_expensive(trader):
    """单股价格超出max_amount时应返回0"""
    shares = trader.suggest_shares("000001", 100000.0, "A", max_amount=10000)
    assert shares == 0


# ─── validate_order tests ─────────────────────────────────────────────────────

def test_validate_order_passes_basic(trader):
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="000001", direction="buy", last_price=10.0,
        strategy="ma_cross", signal_reason="MA金叉",
        market="A",
    )
    with patch.object(trader, "_check_trading_hours", return_value=(True, "")), \
         patch.object(trader, "_check_cooldown", return_value=(True, "")):
        result = trader.validate_order(req, max_amount_cny=50000, max_amount_hkd=50000, max_daily=3)
    assert result.passed is True


def test_validate_order_blocked_by_amount(trader):
    """预估金额超出限额应被拦截"""
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="000001", direction="buy", last_price=600.0,
        strategy="ma_cross", signal_reason="MA金叉",
        market="A",
    )
    with patch.object(trader, "_check_trading_hours", return_value=(True, "")), \
         patch.object(trader, "_check_cooldown", return_value=(True, "")):
        result = trader.validate_order(req, max_amount_cny=5000, max_amount_hkd=50000, max_daily=3)
    assert result.passed is False


def test_validate_order_blocked_by_daily_limit(trader):
    """当日下单次数超出应被拦截"""
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="000001", direction="buy", last_price=10.0,
        strategy="ma_cross", signal_reason="MA金叉",
        market="A",
    )
    with patch.object(trader, "_check_trading_hours", return_value=(True, "")), \
         patch.object(trader, "_check_cooldown", return_value=(True, "")), \
         patch.object(trader, "_count_today_orders", return_value=3):
        result = trader.validate_order(req, max_amount_cny=50000, max_amount_hkd=50000, max_daily=3)
    assert result.passed is False
    assert "次" in result.reason


def test_validate_order_warns_outside_hours(trader):
    """非交易时段应有橙色警告但不拦截"""
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="000001", direction="buy", last_price=10.0,
        strategy="ma_cross", signal_reason="MA金叉",
        market="A",
    )
    with patch.object(trader, "_check_trading_hours", return_value=(False, "非交易时段")), \
         patch.object(trader, "_check_cooldown", return_value=(True, "")):
        result = trader.validate_order(req, max_amount_cny=50000, max_amount_hkd=50000, max_daily=3)
    assert result.passed is True
    assert result.warning != ""


def test_validate_order_blocked_by_cooldown(trader):
    """冷却期内重复检测应被拦截"""
    from app.core.real_trader import OrderRequest
    req = OrderRequest(
        code="000001", direction="buy", last_price=10.0,
        strategy="ma_cross", signal_reason="MA金叉",
        market="A",
    )
    with patch.object(trader, "_check_trading_hours", return_value=(True, "")), \
         patch.object(trader, "_check_cooldown", return_value=(False, "冷却期内")):
        result = trader.validate_order(req, max_amount_cny=50000, max_amount_hkd=50000, max_daily=3)
    assert result.passed is False


# ─── get_hk_lot_size tests ────────────────────────────────────────────────────

def test_get_hk_lot_size_fallback():
    """akshare 不可用时应返回默认值100"""
    with patch("app.core.real_trader.ak") as mock_ak:
        mock_ak.stock_hk_spot.side_effect = Exception("network error")
        from app.core.real_trader import get_hk_lot_size
        result = get_hk_lot_size("06809")
    assert result == 100
