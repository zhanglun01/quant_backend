"""Tests for real_orders storage functions"""
import os
import tempfile
import pytest
import pandas as pd


@pytest.fixture
def tmp_db(monkeypatch):
    """Use a temp DB for each test"""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name
    monkeypatch.setattr("app.config.DB_PATH", db_path)
    # Re-import storage so init_db() uses the patched DB_PATH
    import importlib
    import app.data.storage as storage_mod
    importlib.reload(storage_mod)
    yield storage_mod
    os.unlink(db_path)


def test_save_and_load_real_order(tmp_db):
    order = {
        "code": "06809",
        "direction": "buy",
        "shares": 200,
        "ref_price": 228.0,
        "est_amount": 45614.0,
        "strategy": "trend_pullback",
        "signal_reason": "RSI 从超卖区回升",
        "status": "pending_manual",
        "create_time": "2026-04-27 10:32:00",
        "market": "HK",
    }
    tmp_db.save_real_order(order)
    df = tmp_db.load_real_orders(10)
    assert len(df) == 1
    assert df.iloc[0]["code"] == "06809"
    assert df.iloc[0]["market"] == "HK"
    assert df.iloc[0]["status"] == "pending_manual"


def test_load_real_orders_empty(tmp_db):
    df = tmp_db.load_real_orders(10)
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 0


def test_load_real_orders_limit(tmp_db):
    for i in range(5):
        tmp_db.save_real_order({
            "code": f"0000{i}",
            "direction": "buy",
            "shares": 100,
            "ref_price": 10.0,
            "est_amount": 1000.0,
            "strategy": "ma_cross",
            "signal_reason": "test",
            "status": "pending_manual",
            "create_time": f"2026-04-27 10:0{i}:00",
            "market": "A",
        })
    df = tmp_db.load_real_orders(3)
    assert len(df) == 3
