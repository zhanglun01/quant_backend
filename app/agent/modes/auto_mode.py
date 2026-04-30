"""全自动选股模式"""
import json

_MARKET_LABELS = {"A": "A 股", "HK": "港股", "all": "A 股 + 港股"}


def build_task(criteria_dict: dict) -> str:
    market = criteria_dict.get("market", "A")
    label = _MARKET_LABELS.get(market, "A 股")
    return (
        f"请自动扫描{label}，找出最值得关注的股票，并保存推荐结果。\n"
        f"筛选条件：{json.dumps(criteria_dict or {}, ensure_ascii=False)}\n"
        "请开始工作。"
    )
