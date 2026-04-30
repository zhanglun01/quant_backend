"""Agent tools 单元测试"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from app.agent.tools import TOOLS, execute_tool


class TestToolSchemas:
    def test_all_required_tools_present(self):
        names = {t["name"] for t in TOOLS}
        required = {
            "get_stock_list", "screen_stocks", "run_technical_analysis",
            "run_backtest", "run_strategy_signals", "save_recommendation",
            "notify", "get_saved_results",
        }
        assert required == names

    def test_each_tool_has_schema(self):
        for t in TOOLS:
            assert "name" in t
            assert "description" in t
            assert "input_schema" in t
            assert t["input_schema"]["type"] == "object"

    def test_unknown_tool_returns_error(self):
        result = execute_tool("nonexistent_tool", {})
        assert result["ok"] is False
        assert "Unknown tool" in result["error"]


import pandas as pd


class TestGetStockList:
    def test_returns_list_of_dicts(self, mock_stock_list_df, mocker):
        mocker.patch("app.agent.tools._raw_get_stock_list", return_value=mock_stock_list_df)
        result = execute_tool("get_stock_list", {"market": "A"})
        assert result["ok"] is True
        assert isinstance(result["data"], list)
        assert len(result["data"]) > 0
        assert "code" in result["data"][0]
        assert "name" in result["data"][0]

    def test_hk_filter(self, mocker):
        df = pd.DataFrame({
            "code": ["600519", "00700"],
            "name": ["贵州茅台", "腾讯控股"],
            "market": ["A股", "港股"],
        })
        mocker.patch("app.agent.tools._raw_get_stock_list", return_value=df)
        result = execute_tool("get_stock_list", {"market": "HK"})
        assert result["ok"] is True
        codes = [r["code"] for r in result["data"]]
        assert "00700" in codes
        assert "600519" not in codes


class TestScreenStocks:
    def test_fundamental_filter_applied(self, mock_spot_df, mock_stock_list_df, mocker):
        import akshare as ak
        mocker.patch.object(ak, "stock_zh_a_spot_em", return_value=mock_spot_df)
        mocker.patch("app.agent.tools._get_cached_data",
                     return_value=pd.DataFrame())  # 技术筛选将跳过空数据
        symbols = mock_stock_list_df["code"].tolist()
        result = execute_tool("screen_stocks", {"symbols": symbols, "criteria": {}})
        assert result["ok"] is True
        assert isinstance(result["data"], list)

    def test_empty_symbols_returns_empty(self, mocker):
        result = execute_tool("screen_stocks", {"symbols": [], "criteria": {}})
        assert result["ok"] is True
        assert result["data"] == []
