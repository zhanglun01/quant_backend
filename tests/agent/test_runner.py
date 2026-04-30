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
    return AgentRunner(api_key="test-key", model="claude-haiku-4-5-20251001")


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

        # 第一次：tool_use
        stream1 = make_mock_claude_response([tool_block], stop_reason="tool_use")
        # 第二次：end_turn
        stream2 = make_mock_claude_response([text_block], stop_reason="end_turn")

        progress_msgs = []
        call_count = [0]

        def mock_stream_factory(**kwargs):
            call_count[0] += 1
            return stream1 if call_count[0] == 1 else stream2

        with patch.object(runner.client.messages, "stream",
                          side_effect=mock_stream_factory):
            runner.execute(
                task="开始",
                mode="auto",
                criteria={},
                progress_cb=progress_msgs.append,
            )

        assert call_count[0] == 2
        # notify 工具触发了 progress_cb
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
        call_count = [0]

        def mock_stream_factory(**kwargs):
            call_count[0] += 1
            return stream1 if call_count[0] == 1 else stream2

        with patch.object(runner.client.messages, "stream",
                          side_effect=mock_stream_factory):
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
