"""AgentRunner 测试（mock Claude API，不需要真实 API Key）"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from unittest.mock import patch, MagicMock
from app.agent.runner import AgentRunner
from tests.agent.conftest import (
    make_mock_claude_response, make_text_block, make_tool_use_block,
)


@pytest.fixture
def runner():
    return AgentRunner(config={"provider": "anthropic", "api_key": "test-key", "model": "claude-haiku-4-5-20251001"})


class TestAgentRunnerSingleTurn:
    def test_text_only_response(self, runner):
        """Claude 直接返回文本（无工具调用）"""
        mock_stream = make_mock_claude_response(
            [make_text_block("分析完成，当前市场无明显机会。")],
            stop_reason="end_turn",
        )
        with patch.object(runner.client.messages, "stream", return_value=mock_stream):
            runner.execute(
                task="分析一下当前市场",
                mode="chat",
                criteria={},
                progress_cb=lambda m: None,
                result_cb=lambda d: None,
            )

    def test_history_accumulated(self, runner):
        """多次调用后，对话历史应累积"""
        mock_stream = make_mock_claude_response(
            [make_text_block("好的。")], stop_reason="end_turn"
        )
        with patch.object(runner.client.messages, "stream", return_value=mock_stream):
            runner.execute("第一轮", "chat", {})
        assert len(runner._histories["chat"]) == 2  # user + assistant
        assert runner._histories["chat"][0]["role"] == "user"
        assert runner._histories["chat"][1]["role"] == "assistant"

    def test_mode_histories_isolated(self, runner):
        """不同模式的 history 互不影响"""
        mock_stream = make_mock_claude_response(
            [make_text_block("ok")], stop_reason="end_turn"
        )
        with patch.object(runner.client.messages, "stream", return_value=mock_stream):
            runner.execute("auto task", "auto", {})
        assert len(runner._histories["chat"]) == 0
        assert len(runner._histories["auto"]) == 2


class TestAgentRunnerToolUse:
    def test_single_tool_call_loop(self, runner):
        """Claude 先调用工具，再返回文本"""
        tool_block = make_tool_use_block("notify", {"message": "开始分析", "level": "info"})
        text_block = make_text_block("分析完成。")

        stream1 = make_mock_claude_response([tool_block], stop_reason="tool_use")
        stream2 = make_mock_claude_response([text_block], stop_reason="end_turn")

        progress_msgs = []

        with patch.object(runner.client.messages, "stream",
                          side_effect=[stream1, stream2]):
            runner.execute(
                task="开始",
                mode="auto",
                criteria={},
                progress_cb=progress_msgs.append,
            )

        assert any("开始分析" in m for m in progress_msgs)

    def test_save_recommendation_triggers_result_cb(self, runner, tmp_path, mocker):
        """save_recommendation 工具调用触发 result_cb"""
        mocker.patch("app.data.storage.DB_PATH", str(tmp_path / "test.db"))

        rec_block = make_tool_use_block("save_recommendation", {
            "code": "600519", "name": "贵州茅台",
            "reason": "均线多头+MACD金叉", "score": 88.0,
            "signal": "买入", "backtest_return": 25.0,
        })
        text_block = make_text_block("已保存推荐。")

        stream1 = make_mock_claude_response([rec_block], stop_reason="tool_use")
        stream2 = make_mock_claude_response([text_block], stop_reason="end_turn")

        results = []

        with patch.object(runner.client.messages, "stream",
                          side_effect=[stream1, stream2]):
            runner.execute(
                task="推荐股票",
                mode="auto",
                criteria={},
                result_cb=results.append,
            )

        assert len(results) == 1
        assert results[0]["code"] == "600519"

    def test_api_error_raises(self, runner):
        """Claude API 抛出异常时，execute 应传播异常"""
        import anthropic
        with patch.object(runner.client.messages, "stream",
                          side_effect=anthropic.APIConnectionError(request=MagicMock())):
            with pytest.raises(anthropic.APIConnectionError):
                runner.execute("test", "chat", {})


class TestAgentRunnerIntegration:
    """模拟完整的 auto 模式 agentic loop：工具调用链 → 最终保存推荐"""

    def test_full_auto_pipeline_mocked(self, tmp_path, mocker):
        mocker.patch("app.data.storage.DB_PATH", str(tmp_path / "test.db"))

        runner = AgentRunner(config={"provider": "anthropic", "api_key": "test-key", "model": "claude-haiku-4-5-20251001"})

        mocker.patch(
            "app.agent.tools._HANDLERS",
            {
                "get_stock_list": lambda **kw: [
                    {"code": "600519", "name": "贵州茅台", "market": "A股"},
                    {"code": "000001", "name": "平安银行", "market": "A股"},
                ],
                "screen_stocks": lambda **kw: [
                    {"code": "600519", "name": "贵州茅台",
                     "score": 88.0, "tech_info": {"rsi": 55.0}},
                ],
                "run_technical_analysis": lambda **kw: {
                    "trend": "温和上涨", "trend_score": 45.0,
                    "signals": {"均线": "多头排列"}, "summary": "技术形态良好",
                },
                "run_backtest": lambda **kw: {
                    "strategy_type": "macd", "sharpe_ratio": 1.2,
                    "total_return": 23.5, "win_rate": 55.0, "total_trades": 8,
                },
                "save_recommendation": lambda **kw: {
                    "id": 1, "code": kw["code"], "name": kw["name"],
                    "score": kw["score"],
                },
                "notify": lambda **kw: {"notified": True},
            }
        )

        steps = [
            ([make_tool_use_block("notify",        {"message": "开始扫描 A 股"},      "t1")], "tool_use"),
            ([make_tool_use_block("get_stock_list", {"market": "A"},                   "t2")], "tool_use"),
            ([make_tool_use_block("screen_stocks",  {"symbols": ["600519"], "criteria": {}}, "t3")], "tool_use"),
            ([make_tool_use_block("run_technical_analysis", {"symbol": "600519"},      "t4")], "tool_use"),
            ([make_tool_use_block("run_backtest",   {"symbol": "600519"},              "t5")], "tool_use"),
            ([make_tool_use_block("save_recommendation", {
                "code": "600519", "name": "贵州茅台",
                "reason": "均线多头+MACD金叉", "score": 88.0,
                "signal": "买入", "backtest_return": 23.5,
            }, "t6")], "tool_use"),
            ([make_text_block("分析完成，找到 1 只优质标的：贵州茅台。")], "end_turn"),
        ]

        call_count = [0]

        def mock_stream_factory(**kwargs):
            idx = call_count[0]
            call_count[0] += 1
            blocks, stop_reason = steps[min(idx, len(steps) - 1)]
            return make_mock_claude_response(blocks, stop_reason)

        results = []
        progress_msgs = []

        with patch.object(runner.client.messages, "stream", side_effect=mock_stream_factory):
            runner.execute(
                task="扫描A股",
                mode="auto",
                criteria={},
                progress_cb=progress_msgs.append,
                result_cb=results.append,
            )

        assert call_count[0] == 7
        assert len(results) == 1
        assert results[0]["code"] == "600519"
        assert any("开始扫描" in m for m in progress_msgs)
