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
