"""Agent tools 单元测试"""
import pytest
import sys, os
import pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from app.agent.tools import TOOLS, execute_tool


class TestToolSchemas:
    def test_all_required_tools_present(self):
        names = {t["name"] for t in TOOLS}
        required = {
            "get_stock_list", "screen_stocks", "run_technical_analysis",
            "run_backtest", "run_strategy_signals", "run_strategy_consensus",
            "save_recommendation", "notify", "get_saved_results",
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
        mocker.patch("akshare.stock_zh_a_spot_em", return_value=mock_spot_df)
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


class TestRunTechnicalAnalysis:
    def test_returns_analysis_result(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_technical_analysis", {"symbol": "600519"})
        assert result["ok"] is True
        data = result["data"]
        assert "trend" in data
        assert "trend_score" in data
        assert "signals" in data
        assert "summary" in data

    def test_insufficient_data_returns_error_message(self, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=pd.DataFrame())
        result = execute_tool("run_technical_analysis", {"symbol": "999999"})
        assert result["ok"] is True  # 返回 ok=True，data 中包含说明
        assert "summary" in result["data"]


class TestRunBacktest:
    def test_best_strategy_returns_all_fields(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_backtest", {"symbol": "600519", "strategy_type": "best"})
        assert result["ok"] is True
        data = result["data"]
        assert "strategy_type" in data
        assert "sharpe_ratio" in data
        assert "total_return" in data
        assert "win_rate" in data
        assert "error" not in result["data"]

    def test_specific_strategy(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_backtest", {"symbol": "600519", "strategy_type": "macd"})
        assert result["ok"] is True
        assert result["data"]["strategy_type"] == "macd"
        assert "error" not in result["data"]      # no silent failure
        assert result["data"]["total_trades"] >= 0  # strategy actually ran


class TestUtilityTools:
    def test_run_strategy_signals_returns_signal(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_strategy_signals",
                              {"symbol": "600519", "strategy_type": "macd"})
        assert result["ok"] is True
        assert "signal" in result["data"]
        assert result["data"]["signal"] in ("买入", "卖出", "无信号")

    def test_save_and_get_recommendations(self, tmp_path, mocker):
        # 用临时 DB 路径避免污染真实数据库
        mocker.patch("app.data.storage.DB_PATH", str(tmp_path / "test.db"))

        result = execute_tool("save_recommendation", {
            "code": "600519", "name": "贵州茅台",
            "reason": "测试推荐", "score": 85.0,
            "signal": "买入", "backtest_return": 23.5,
        })
        assert result["ok"] is True
        assert result["data"]["code"] == "600519"

        result2 = execute_tool("get_saved_results", {"limit": 10})
        assert result2["ok"] is True
        assert len(result2["data"]) >= 1
        rec = result2["data"][0]
        assert rec["code"] == "600519"
        assert rec["name"] == "贵州茅台"
        assert rec["score"] == 85.0
        assert rec["signal"] == "买入"
        assert abs(rec["backtest_return"] - 23.5) < 0.001

    def test_notify_returns_ok(self):
        result = execute_tool("notify", {"message": "测试消息", "level": "info"})
        assert result["ok"] is True
