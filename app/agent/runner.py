"""AgentRunner + AgentWorker"""
from __future__ import annotations
from typing import Callable, Optional

import anthropic
from PySide6.QtCore import QThread, Signal

from app.agent.tools import TOOLS, execute_tool
from app.agent.prompts import get_system_prompt


class AgentRunner:
    """纯 Python Agent 执行逻辑，不依赖 Qt，便于单元测试。"""

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-6"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        # 三种模式各自独立的对话历史
        self._histories: dict[str, list] = {"auto": [], "pool": [], "chat": []}

    def clear_history(self, mode: str):
        if mode in self._histories:
            self._histories[mode] = []

    def execute(
        self,
        task: str,
        mode: str,
        criteria: dict,
        progress_cb: Optional[Callable[[str], None]] = None,
        result_cb: Optional[Callable[[dict], None]] = None,
    ):
        """
        执行 agentic loop 直到 Claude 返回 end_turn。

        progress_cb: 每次工具调用或 notify 时回调 (message: str)
        result_cb:   每次 save_recommendation 成功时回调 (data: dict)
        """
        system = get_system_prompt(mode, criteria)
        history = self._histories.get(mode, [])
        messages = history + [{"role": "user", "content": task}]

        while True:
            with self.client.messages.stream(
                model=self.model,
                max_tokens=4096,
                system=system,
                tools=TOOLS,
                messages=messages,
            ) as stream:
                response = stream.get_final_message()

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                break

            # 处理工具调用
            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue

                # notify 工具：直接发送进度通知
                if block.name == "notify" and progress_cb:
                    msg = block.input.get("message", "")
                    progress_cb(msg)
                elif progress_cb:
                    progress_cb(f"[{block.name}] {list(block.input.keys())}")

                result = execute_tool(block.name, block.input)

                # save_recommendation 成功：触发 result_cb
                if block.name == "save_recommendation" and result["ok"] and result_cb:
                    result_cb(result["data"])

                tool_results.append({
                    "type":        "tool_result",
                    "tool_use_id": block.id,
                    "content":     str(result),
                })

            if not tool_results:
                break  # no tools to dispatch — exit regardless of stop_reason
            messages.append({"role": "user", "content": tool_results})

        # 保留最近 80 条消息，避免 context 过长
        self._histories[mode] = messages[-80:]


class AgentWorker(QThread):
    """Qt 线程包装器，在后台线程运行 AgentRunner.execute。"""

    progress_signal = Signal(str)
    result_signal   = Signal(dict)
    error_signal    = Signal(str)
    done_signal     = Signal()

    def __init__(
        self,
        runner: AgentRunner,
        task: str,
        mode: str,
        criteria: dict,
    ):
        super().__init__()
        self.runner   = runner
        self.task     = task
        self.mode     = mode
        self.criteria = criteria

    def run(self):
        try:
            self.runner.execute(
                task=self.task,
                mode=self.mode,
                criteria=self.criteria,
                progress_cb=self.progress_signal.emit,
                result_cb=self.result_signal.emit,
            )
        except Exception as e:
            self.error_signal.emit(str(e))
        finally:
            self.done_signal.emit()
