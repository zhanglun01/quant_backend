"""股票池分析模式"""


def build_task(symbols: list, criteria_dict: dict = None) -> str:
    symbols_str = "、".join(symbols) if symbols else "（未提供）"
    return (
        f"请对以下股票池进行多策略共识分析：{symbols_str}。\n"
        "对每只股票运行全部7种策略共识分析（run_strategy_consensus），"
        "再结合技术分析和回测，给出涨跌共识预期和综合排名。\n"
        "请开始分析。"
    )
