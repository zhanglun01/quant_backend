"""全自动选股模式"""
import json


def build_task(criteria_dict: dict) -> str:
    """构建传给 AgentRunner 的任务字符串"""
    return (
        "请按照以下条件自动扫描 A 股，找出最值得关注的股票，并保存推荐结果。\n"
        f"筛选条件：{json.dumps(criteria_dict or {}, ensure_ascii=False)}\n"
        "请开始工作。"
    )
