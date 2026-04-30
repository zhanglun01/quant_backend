"""AgentRunner + AgentWorker — 多厂商支持"""
from __future__ import annotations
import json
import threading
from typing import Callable, Optional

import anthropic
from PySide6.QtCore import QThread, Signal

from app.agent.tools import TOOLS, execute_tool, get_openai_tools
from app.agent.prompts import get_system_prompt

# 各厂商预设 base_url
PROVIDER_BASE_URLS = {
    "anthropic": None,
    "openai":    None,
    "deepseek":  "https://api.deepseek.com",
    "gemini":    "https://generativelanguage.googleapis.com/v1beta/openai/",
    "custom":    None,
}


class AgentRunner:
    """纯 Python Agent 执行逻辑，支持 Anthropic 和所有 OpenAI-compatible 厂商。"""

    def __init__(self, config: dict):
        self.model    = config.get("model", "claude-sonnet-4-6")
        self.provider = config.get("provider", "anthropic")
        self._histories: dict[str, list] = {"auto": [], "pool": [], "chat": []}

        api_key  = config.get("api_key", "")
        base_url = config.get("base_url") or PROVIDER_BASE_URLS.get(self.provider)

        if self.provider == "anthropic":
            self.client = anthropic.Anthropic(api_key=api_key)
        else:
            from openai import OpenAI
            kwargs = {"api_key": api_key}
            if base_url:
                kwargs["base_url"] = base_url
            self.client = OpenAI(**kwargs)

    def clear_history(self, mode: str):
        if mode in self._histories:
            self._histories[mode] = []

    def execute(
        self,
        task: str,
        mode: str,
        criteria: dict,
        progress_cb: Optional[Callable[[str], None]] = None,
        result_cb:   Optional[Callable[[dict], None]] = None,
        stop_check:  Optional[Callable[[], bool]] = None,
    ):
        if self.provider == "anthropic":
            self._execute_anthropic(task, mode, criteria, progress_cb, result_cb, stop_check)
        else:
            self._execute_openai(task, mode, criteria, progress_cb, result_cb, stop_check)

    # ── Anthropic ──────────────────────────────────────────────────────────

    def _execute_anthropic(self, task, mode, criteria, progress_cb, result_cb, stop_check=None):
        system   = get_system_prompt(mode, criteria)
        history  = self._histories.get(mode, [])
        messages = history + [{"role": "user", "content": task}]

        while True:
            if stop_check and stop_check():
                if progress_cb:
                    progress_cb("⏹ 已手动停止分析")
                break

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

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                if block.name == "notify" and progress_cb:
                    progress_cb(block.input.get("message", ""))
                elif progress_cb:
                    progress_cb(f"[{block.name}] {list(block.input.keys())}")

                result = execute_tool(block.name, block.input)
                if block.name == "save_recommendation" and result["ok"] and result_cb:
                    result_cb(result["data"])

                tool_results.append({
                    "type":        "tool_result",
                    "tool_use_id": block.id,
                    "content":     str(result),
                })

            if not tool_results:
                break

            if stop_check and stop_check():
                if progress_cb:
                    progress_cb("⏹ 已手动停止分析")
                break

            messages.append({"role": "user", "content": tool_results})

        self._histories[mode] = messages[-80:]

    # ── OpenAI-compatible ──────────────────────────────────────────────────

    def _execute_openai(self, task, mode, criteria, progress_cb, result_cb, stop_check=None):
        system   = get_system_prompt(mode, criteria)
        history  = self._histories.get(mode, [])
        messages = [{"role": "system", "content": system}] + history + [
            {"role": "user", "content": task}
        ]
        oai_tools = get_openai_tools()

        while True:
            if stop_check and stop_check():
                if progress_cb:
                    progress_cb("⏹ 已手动停止分析")
                break

            response = self.client.chat.completions.create(
                model=self.model,
                max_tokens=4096,
                tools=oai_tools,
                tool_choice="auto",
                messages=messages,
            )
            msg     = response.choices[0].message
            finish  = response.choices[0].finish_reason

            assistant_msg: dict = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                assistant_msg["tool_calls"] = [tc.model_dump() for tc in msg.tool_calls]
            # DeepSeek R1 / thinking models require reasoning_content echoed back
            if getattr(msg, "reasoning_content", None):
                assistant_msg["reasoning_content"] = msg.reasoning_content
            messages.append(assistant_msg)

            if finish != "tool_calls" or not msg.tool_calls:
                break

            for tc in msg.tool_calls:
                name   = tc.function.name
                params = json.loads(tc.function.arguments)

                if name == "notify" and progress_cb:
                    progress_cb(params.get("message", ""))
                elif progress_cb:
                    progress_cb(f"[{name}] {list(params.keys())}")

                result = execute_tool(name, params)
                if name == "save_recommendation" and result["ok"] and result_cb:
                    result_cb(result["data"])

                messages.append({
                    "role":         "tool",
                    "tool_call_id": tc.id,
                    "content":      str(result),
                })

            if stop_check and stop_check():
                if progress_cb:
                    progress_cb("⏹ 已手动停止分析")
                break

        # 去掉 system 消息再存历史
        self._histories[mode] = [m for m in messages if m.get("role") != "system"][-80:]


class AgentWorker(QThread):
    """Qt 线程包装器，在后台线程运行 AgentRunner.execute。"""

    progress_signal = Signal(str)
    result_signal   = Signal(dict)
    error_signal    = Signal(str)
    done_signal     = Signal()

    def __init__(self, runner: AgentRunner, task: str, mode: str, criteria: dict):
        super().__init__()
        self.runner   = runner
        self.task     = task
        self.mode     = mode
        self.criteria = criteria
        self._stop_event = threading.Event()

    def request_stop(self):
        """协作式停止：在当前 LLM 调用/工具调用完成后停止。"""
        self._stop_event.set()

    def run(self):
        try:
            self.runner.execute(
                task=self.task,
                mode=self.mode,
                criteria=self.criteria,
                progress_cb=self.progress_signal.emit,
                result_cb=self.result_signal.emit,
                stop_check=self._stop_event.is_set,
            )
        except Exception as e:
            self.error_signal.emit(str(e))
        finally:
            self.done_signal.emit()
