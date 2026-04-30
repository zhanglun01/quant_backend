"""应用配置持久化到 ~/.quant-analyzer/config.json"""
from __future__ import annotations
import json
import os
from app.config import AGENT_CONFIG_DIR, AGENT_CONFIG_PATH, DEFAULT_MODEL, DEFAULT_BACKEND


_DEFAULTS = {
    "backend":  DEFAULT_BACKEND,
    "provider": "anthropic",   # anthropic | openai | deepseek | gemini | custom
    "api_key":  "",
    "base_url": "",            # custom endpoint, empty = provider default
    "model":    DEFAULT_MODEL,
    "auto_scan": {
        "market":     ["A"],
        "max_stocks": 500,
        "schedule":   "manual",
    },
}


def load_config() -> dict:
    os.makedirs(AGENT_CONFIG_DIR, exist_ok=True)
    if not os.path.exists(AGENT_CONFIG_PATH):
        return dict(_DEFAULTS)
    try:
        with open(AGENT_CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        merged = dict(_DEFAULTS)
        merged.update(data)
        return merged
    except Exception:
        return dict(_DEFAULTS)


def save_config(config: dict):
    os.makedirs(AGENT_CONFIG_DIR, exist_ok=True)
    with open(AGENT_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def get_api_key() -> str:
    return load_config().get("api_key", "")


def get_model() -> str:
    return load_config().get("model", DEFAULT_MODEL)
