"""config_manager 和 modes 测试"""
import pytest
import json
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))


class TestConfigManager:
    def test_load_config_returns_defaults_when_missing(self, tmp_path, mocker):
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_PATH", str(tmp_path / "config.json"))
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_DIR", str(tmp_path))
        from app.agent.config_manager import load_config
        cfg = load_config()
        assert "api_key" in cfg
        assert "model" in cfg
        assert cfg["api_key"] == ""

    def test_save_and_load_roundtrip(self, tmp_path, mocker):
        path = str(tmp_path / "config.json")
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_PATH", path)
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_DIR", str(tmp_path))
        from app.agent.config_manager import save_config, load_config
        save_config({"api_key": "sk-test", "model": "claude-haiku-4-5-20251001"})
        cfg = load_config()
        assert cfg["api_key"] == "sk-test"
        assert cfg["model"] == "claude-haiku-4-5-20251001"

    def test_load_config_handles_corrupt_file(self, tmp_path, mocker):
        path = str(tmp_path / "config.json")
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_PATH", path)
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_DIR", str(tmp_path))
        with open(path, "w") as f:
            f.write("not json")
        from app.agent.config_manager import load_config
        cfg = load_config()
        assert "api_key" in cfg  # falls back to defaults

    def test_get_api_key(self, tmp_path, mocker):
        path = str(tmp_path / "config.json")
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_PATH", path)
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_DIR", str(tmp_path))
        from app.agent.config_manager import save_config, get_api_key
        save_config({"api_key": "sk-abc", "model": "claude-sonnet-4-6"})
        assert get_api_key() == "sk-abc"

    def test_get_model(self, tmp_path, mocker):
        path = str(tmp_path / "config.json")
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_PATH", path)
        mocker.patch("app.agent.config_manager.AGENT_CONFIG_DIR", str(tmp_path))
        from app.agent.config_manager import save_config, get_model
        save_config({"api_key": "", "model": "claude-opus-4-7"})
        assert get_model() == "claude-opus-4-7"


class TestModes:
    def test_auto_build_task_contains_scan(self):
        from app.agent.modes.auto_mode import build_task
        t = build_task({"market_cap_min": 50.0})
        assert "扫描" in t
        assert "50" in t

    def test_pool_build_task_contains_symbols(self):
        from app.agent.modes.pool_mode import build_task
        t = build_task(["600519", "000001"])
        assert "600519" in t
        assert "000001" in t

    def test_pool_build_task_empty_symbols(self):
        from app.agent.modes.pool_mode import build_task
        t = build_task([])
        assert "未提供" in t

    def test_chat_build_task_passthrough(self):
        from app.agent.modes.chat_mode import build_task
        t = build_task("帮我分析600519")
        assert t == "帮我分析600519"
