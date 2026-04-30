"""共享 fixtures：合成日线数据 + mock 市场数据"""
import pytest
import pandas as pd
import numpy as np
from unittest.mock import MagicMock


@pytest.fixture
def sample_df():
    """200个交易日的合成日线数据，足够计算所有指标（MA60需要60条）"""
    np.random.seed(42)
    dates = pd.date_range("2024-01-01", periods=200, freq="B")
    close = 100.0 + np.random.randn(200).cumsum() * 0.5
    close = close.clip(50, 200)
    df = pd.DataFrame({
        "date": dates,
        "open":   close * (1 + np.random.randn(200) * 0.003),
        "high":   close * (1 + abs(np.random.randn(200)) * 0.008),
        "low":    close * (1 - abs(np.random.randn(200)) * 0.008),
        "close":  close,
        "volume": np.random.randint(1_000_000, 10_000_000, 200).astype(float),
        "amount": np.random.randint(100_000_000, 1_000_000_000, 200).astype(float),
        "code":   "600519",
    })
    df["pct_change"] = df["close"].pct_change() * 100
    return df


@pytest.fixture
def mock_stock_list_df():
    return pd.DataFrame({
        "code":   ["600519", "000001", "002415", "300750", "601318"],
        "name":   ["贵州茅台", "平安银行", "海康威视", "宁德时代", "中国平安"],
        "market": ["A股"] * 5,
    })


@pytest.fixture
def mock_spot_df():
    """模拟 akshare stock_zh_a_spot_em() 返回的实时行情数据"""
    return pd.DataFrame({
        "代码":      ["600519", "000001", "002415", "300750", "601318",
                     "688001", "899001", "000002", "600000"],
        "名称":      ["贵州茅台", "平安银行", "海康威视", "宁德时代", "中国平安",
                     "华兴源创", "北交所股", "万科A", "浦发银行"],
        "最新价":    [1710.0, 10.5, 35.2, 180.0, 42.0,
                     55.0, 20.0, 8.0, 7.5],
        "涨跌幅":    [0.5, 1.2, -0.3, 2.1, 0.8,
                     3.5, 1.0, -9.9, 0.2],
        "换手率":    [0.8, 5.2, 3.1, 8.5, 2.3,
                     4.1, 0.3, 10.5, 1.5],
        "市盈率-动态": [30.0, 5.5, 22.0, 40.0, 8.0,
                      18.0, 15.0, 12.0, 6.0],
        "市净率":    [8.0, 0.7, 4.5, 6.0, 1.2,
                     2.5, 1.8, 0.5, 0.6],
        "总市值":    [2.1e12, 1.2e11, 3.3e11, 4.2e11, 7.8e11,
                     5.0e10, 2.0e10, 9.5e10, 1.2e11],
        "流通市值":  [2.0e12, 1.1e11, 3.0e11, 4.0e11, 7.5e11,
                     4.5e10, 1.8e10, 9.0e10, 1.1e11],
        "量比":      [0.8, 1.5, 1.2, 2.0, 0.9,
                     1.1, 0.4, 0.7, 1.0],
        "上市时间":  ["20010827"] * 9,
    })


def make_mock_claude_response(content_blocks, stop_reason="end_turn"):
    """构造 mock Claude stream response"""
    mock_response = MagicMock()
    mock_response.content = content_blocks
    mock_response.stop_reason = stop_reason
    mock_stream = MagicMock()
    mock_stream.get_final_message.return_value = mock_response
    mock_stream.__enter__ = MagicMock(return_value=mock_stream)
    mock_stream.__exit__ = MagicMock(return_value=False)
    return mock_stream


def make_text_block(text):
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


def make_tool_use_block(name, input_dict, tool_id="toolu_01"):
    block = MagicMock()
    block.type = "tool_use"
    block.name = name
    block.id = tool_id
    block.input = input_dict
    return block
