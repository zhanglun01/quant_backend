"""股票池分析模式"""


def build_task(symbols: list, criteria_dict: dict = None) -> str:
    symbols_str = "、".join(symbols) if symbols else "（未提供）"
    return (
        f"请分析以下股票池中的股票，找出最值得关注的标的：{symbols_str}。\n"
        "对每只股票做技术分析和回测，给出综合排名和投资逻辑。\n"
        "请开始分析。"
    )
