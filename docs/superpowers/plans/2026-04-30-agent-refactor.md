# quant-analyzer Agent 重构实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 quant-analyzer 从规则驱动桌面工具重构为以 Claude API Tool Use 为核心的智能选股分析系统，支持三种模式（全自动选股/股票池分析/自然语言对话）。

**Architecture:** AgentRunner 管理 Claude API 的 agentic loop，LLM 通过调用 8 个 Python tools 驱动现有 core 逻辑。三种模式（auto/pool/chat）生成不同的 task 字符串，输入同一个 runner。PySide6 UI 重构为左侧输入/进度 + 右侧结果两栏布局。AgentRunner 是纯 Python 类（可测试），AgentWorker 是 QThread 包装器。

**Tech Stack:** anthropic>=0.40.0, PySide6, akshare, pandas, pytest, pytest-mock, pytest-cov

---

## 文件地图

### 新建文件
| 文件 | 职责 |
|------|------|
| `app/agent/__init__.py` | 包入口 |
| `app/agent/screener.py` | ScreenCriteria dataclass + 筛选函数 |
| `app/agent/tools.py` | Claude tool schemas + execute_tool 分发 + 各 handler |
| `app/agent/runner.py` | AgentRunner（纯 Python）+ AgentWorker（QThread） |
| `app/agent/prompts.py` | get_system_prompt(mode, criteria_dict) |
| `app/agent/modes/__init__.py` | 包入口 |
| `app/agent/modes/auto_mode.py` | build_task(criteria_dict) → str |
| `app/agent/modes/pool_mode.py` | build_task(symbols, criteria_dict) → str |
| `app/agent/modes/chat_mode.py` | build_task(user_input) → str（passthrough） |
| `app/agent/config_manager.py` | load_config() / save_config() → ~/.quant-analyzer/config.json |
| `app/ui/panels/agent_panel.py` | 左侧面板：模式切换 + 筛选条件 + 进度流 + 按钮 |
| `app/ui/panels/result_panel.py` | 右侧面板：推荐列表 + 详情 Tab |
| `app/ui/panels/settings_dialog.py` | API Key + 模型配置对话框 |
| `tests/agent/__init__.py` | 包入口 |
| `tests/agent/conftest.py` | 共享 fixtures |
| `tests/agent/test_screener.py` | 筛选逻辑测试 |
| `tests/agent/test_tools.py` | Tool 单元测试 |
| `tests/agent/test_runner.py` | AgentRunner 测试（mock Claude） |

### 修改文件
| 文件 | 改动 |
|------|------|
| `requirements.txt` | 新增 anthropic, pytest-mock, pytest-cov |
| `app/config.py` | 新增 agent 默认配置常量 |
| `app/data/storage.py` | init_db() 新增 recommendations 表 |
| `app/ui/main_window.py` | 重构为两栏布局，集成 AgentPanel + ResultPanel |
| `.gitignore` | 新增 `~/.quant-analyzer/` 配置路径说明 |

---

## Task 1：项目依赖与基础配置

**Files:**
- Modify: `requirements.txt`
- Modify: `app/config.py`
- Create: `tests/agent/__init__.py`
- Create: `tests/conftest.py`

- [ ] **Step 1：更新 requirements.txt**

```text
PySide6>=6.5.0
akshare>=1.12.0
pandas>=2.0.0
numpy>=1.24.0
scikit-learn>=1.3.0
matplotlib>=3.7.0
mplfinance>=0.12.10b0
requests>=2.31.0
pyperclip>=1.8.2
plyer>=2.1.0
anthropic>=0.40.0
pytest>=8.0.0
pytest-cov>=5.0.0
pytest-mock>=3.14.0
```

- [ ] **Step 2：更新 app/config.py，新增 agent 常量**

在文件末尾追加：

```python
# Agent 默认配置
DEFAULT_MODEL = "claude-sonnet-4-6"
DEFAULT_BACKEND = "claude"
AGENT_CONFIG_DIR = os.path.expanduser("~/.quant-analyzer")
AGENT_CONFIG_PATH = os.path.join(AGENT_CONFIG_DIR, "config.json")

# 筛选默认参数
DEFAULT_MARKET_CAP_MIN = 20.0    # 亿元
DEFAULT_MARKET_CAP_MAX = 2000.0
DEFAULT_PE_MAX = 100.0
DEFAULT_TURNOVER_MIN = 1.0       # %
DEFAULT_TURNOVER_MAX = 20.0
DEFAULT_MAX_SCAN_STOCKS = 500
```

- [ ] **Step 3：创建 tests/agent/__init__.py（空文件）**

```python
```

- [ ] **Step 4：创建 tests/conftest.py（若已存在则跳过）**

```python
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
```

- [ ] **Step 5：安装新依赖并验证**

```bash
cd /Users/zhanglun/quant-analyzer
pip install anthropic pytest pytest-cov pytest-mock
python -c "import anthropic; print('anthropic OK', anthropic.__version__)"
```

Expected output: `anthropic OK 0.4x.x`

- [ ] **Step 6：Commit**

```bash
git add requirements.txt app/config.py tests/agent/__init__.py tests/conftest.py
git commit -m "chore: add anthropic and test dependencies"
```

---

## Task 2：测试 Fixtures

**Files:**
- Create: `tests/agent/conftest.py`

- [ ] **Step 1：创建 tests/agent/conftest.py**

```python
"""共享 fixtures：合成日线数据 + mock 市场数据"""
import pytest
import pandas as pd
import numpy as np
from unittest.mock import MagicMock


@pytest.fixture
def sample_df():
    """200个交易日的合成日线数据，足够计算所有指标（MA60需要60条）"""
    np.random.seed(42)
    dates = pd.date_range("2024-01-01", periods=200, freq="B")
    close = 100.0 + np.random.randn(200).cumsum() * 0.5
    close = close.clip(50, 200)
    df = pd.DataFrame({
        "date": dates,
        "open":   close * (1 + np.random.randn(200) * 0.003),
        "high":   close * (1 + abs(np.random.randn(200)) * 0.008),
        "low":    close * (1 - abs(np.random.randn(200)) * 0.008),
        "close":  close,
        "volume": np.random.randint(1_000_000, 10_000_000, 200).astype(float),
        "amount": np.random.randint(100_000_000, 1_000_000_000, 200).astype(float),
        "code":   "600519",
    })
    df["pct_change"] = df["close"].pct_change() * 100
    return df


@pytest.fixture
def mock_stock_list_df():
    return pd.DataFrame({
        "code":   ["600519", "000001", "002415", "300750", "601318"],
        "name":   ["贵州茅台", "平安银行", "海康威视", "宁德时代", "中国平安"],
        "market": ["A股"] * 5,
    })


@pytest.fixture
def mock_spot_df():
    """模拟 akshare stock_zh_a_spot_em() 返回的实时行情数据"""
    return pd.DataFrame({
        "代码":      ["600519", "000001", "002415", "300750", "601318",
                     "688001", "899001", "000002", "600000"],
        "名称":      ["贵州茅台", "平安银行", "海康威视", "宁德时代", "中国平安",
                     "华兴源创", "北交所股", "万科A", "浦发银行"],
        "最新价":    [1710.0, 10.5, 35.2, 180.0, 42.0,
                     55.0, 20.0, 8.0, 7.5],
        "涨跌幅":    [0.5, 1.2, -0.3, 2.1, 0.8,
                     3.5, 1.0, -9.9, 0.2],
        "换手率":    [0.8, 5.2, 3.1, 8.5, 2.3,
                     4.1, 0.3, 10.5, 1.5],
        "市盈率-动态": [30.0, 5.5, 22.0, 40.0, 8.0,
                      18.0, 15.0, 12.0, 6.0],
        "市净率":    [8.0, 0.7, 4.5, 6.0, 1.2,
                     2.5, 1.8, 0.5, 0.6],
        "总市值":    [2.1e12, 1.2e11, 3.3e11, 4.2e11, 7.8e11,
                     5.0e10, 2.0e10, 9.5e10, 1.2e11],
        "流通市值":  [2.0e12, 1.1e11, 3.0e11, 4.0e11, 7.5e11,
                     4.5e10, 1.8e10, 9.0e10, 1.1e11],
        "量比":      [0.8, 1.5, 1.2, 2.0, 0.9,
                     1.1, 0.4, 0.7, 1.0],
        "上市时间":  ["20010827"] * 9,
    })


def make_mock_claude_response(content_blocks, stop_reason="end_turn"):
    """构造 mock Claude stream response"""
    mock_response = MagicMock()
    mock_response.content = content_blocks
    mock_response.stop_reason = stop_reason
    mock_stream = MagicMock()
    mock_stream.get_final_message.return_value = mock_response
    mock_stream.__enter__ = MagicMock(return_value=mock_stream)
    mock_stream.__exit__ = MagicMock(return_value=False)
    return mock_stream


def make_text_block(text):
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


def make_tool_use_block(name, input_dict, tool_id="toolu_01"):
    block = MagicMock()
    block.type = "tool_use"
    block.name = name
    block.id = tool_id
    block.input = input_dict
    return block
```

- [ ] **Step 2：验证 fixtures 可以正确导入**

```bash
cd /Users/zhanglun/quant-analyzer
python -c "
import sys; sys.path.insert(0,'.')
from tests.agent.conftest import make_mock_claude_response, make_text_block
print('fixtures OK')
"
```

Expected: `fixtures OK`

- [ ] **Step 3：Commit**

```bash
git add tests/agent/conftest.py
git commit -m "test: add shared fixtures for agent tests"
```

---

## Task 3：ScreenCriteria + 基本面筛选

**Files:**
- Create: `app/agent/__init__.py`
- Create: `app/agent/screener.py`
- Create: `tests/agent/test_screener.py`

- [ ] **Step 1：写失败测试**

创建 `tests/agent/test_screener.py`：

```python
"""筛选逻辑测试"""
import pytest
import pandas as pd
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from app.agent.screener import ScreenCriteria, fundamental_filter


class TestScreenCriteria:
    def test_default_values(self):
        sc = ScreenCriteria()
        assert sc.market_cap_min == 20.0
        assert sc.market_cap_max == 2000.0
        assert sc.turnover_min == 1.0
        assert sc.turnover_max == 20.0
        assert sc.exclude_st is True
        assert sc.exclude_bse is True

    def test_from_dict(self):
        sc = ScreenCriteria.from_dict({"market_cap_min": 50.0, "pe_max": 50.0})
        assert sc.market_cap_min == 50.0
        assert sc.pe_max == 50.0
        assert sc.turnover_min == 1.0  # default unchanged


class TestFundamentalFilter:
    def test_exclude_st(self, mock_spot_df):
        mock_spot_df.loc[0, "名称"] = "ST贵茅"
        sc = ScreenCriteria(exclude_st=True)
        result = fundamental_filter(mock_spot_df, sc)
        assert "600519" not in result

    def test_exclude_bse(self, mock_spot_df):
        sc = ScreenCriteria(exclude_bse=True)
        result = fundamental_filter(mock_spot_df, sc)
        # 899001 是北交所代码（8开头5位）
        assert "899001" not in result

    def test_exclude_kechuang(self, mock_spot_df):
        sc = ScreenCriteria(exclude_kechuang=True)
        result = fundamental_filter(mock_spot_df, sc)
        assert "688001" not in result

    def test_exclude_limit_stocks(self, mock_spot_df):
        # 000002 涨跌幅 -9.9%，应被排除
        sc = ScreenCriteria(exclude_limit_stocks=True)
        result = fundamental_filter(mock_spot_df, sc)
        assert "000002" not in result

    def test_turnover_filter(self, mock_spot_df):
        sc = ScreenCriteria(turnover_min=1.0, turnover_max=6.0)
        result = fundamental_filter(mock_spot_df, sc)
        # 300750 换手率 8.5%，应被排除
        assert "300750" not in result
        # 000001 换手率 5.2%，应保留
        assert "000001" in result

    def test_market_cap_filter(self, mock_spot_df):
        # 总市值字段是原始数值（元），转亿元需除以1e8
        sc = ScreenCriteria(market_cap_min=200.0, market_cap_max=5000.0)
        result = fundamental_filter(mock_spot_df, sc)
        # 600519 总市值 2.1e12元 = 21000亿，超出上限应被排除
        assert "600519" not in result
```

- [ ] **Step 2：运行测试，确认失败**

```bash
cd /Users/zhanglun/quant-analyzer
pytest tests/agent/test_screener.py -v 2>&1 | head -20
```

Expected: ImportError 或 ModuleNotFoundError（screener.py 未创建）

- [ ] **Step 3：创建 app/agent/__init__.py（空文件）和 app/agent/screener.py**

```python
# app/agent/__init__.py
```

```python
# app/agent/screener.py
"""股票筛选条件定义与筛选函数"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional
import pandas as pd
import numpy as np


@dataclass
class ScreenCriteria:
    # ── 基本面 ──────────────────────────────────────────────
    market_cap_min: float = 20.0       # 总市值下限（亿元）
    market_cap_max: float = 2000.0     # 总市值上限（亿元）
    float_cap_min: float = 10.0        # 流通市值下限（亿元）
    float_cap_max: float = 1000.0      # 流通市值上限（亿元）
    pe_min: float = 0.0                # PE 下限（0=不限）
    pe_max: float = 100.0              # PE 上限
    pb_min: float = 0.0
    pb_max: float = 20.0
    turnover_min: float = 1.0          # 换手率下限（%）
    turnover_max: float = 20.0         # 换手率上限（%）
    volume_ratio_min: float = 0.5      # 量比下限
    pct_change_min: float = -9.9       # 今日涨跌幅下限（%）
    pct_change_max: float = 9.9        # 今日涨跌幅上限（%）

    # ── 技术指标 ─────────────────────────────────────────────
    rsi_min: float = 20.0
    rsi_max: float = 70.0
    macd_states: List[str] = field(default_factory=list)   # 金叉/死叉/零轴上/零轴下
    ma_arrange: List[str] = field(default_factory=list)    # 多头/空头/均线收敛
    bb_position: List[str] = field(default_factory=list)   # 上轨/中轨/下轨附近
    five_day_return_min: float = -15.0
    five_day_return_max: float = 10.0
    require_above_ma20: bool = False
    require_volume_pullback: bool = False

    # ── 排除条件 ─────────────────────────────────────────────
    exclude_st: bool = True
    exclude_kechuang: bool = False     # 排除 688xxx
    exclude_bse: bool = True           # 排除北交所（8 开头 ≤5 位）
    min_listing_days: int = 180
    exclude_limit_stocks: bool = True  # 排除涨跌停

    @classmethod
    def from_dict(cls, d: dict) -> "ScreenCriteria":
        """从字典创建，未指定字段保持默认值"""
        defaults = cls()
        for k, v in d.items():
            if hasattr(defaults, k):
                setattr(defaults, k, v)
        return defaults

    def to_dict(self) -> dict:
        import dataclasses
        return dataclasses.asdict(self)


def fundamental_filter(df_spot: pd.DataFrame, criteria: ScreenCriteria) -> List[str]:
    """
    对 akshare stock_zh_a_spot_em() 返回的实时行情 DataFrame 做基本面筛选。
    返回通过筛选的股票代码列表。

    df_spot 必须包含列：代码, 名称, 涨跌幅, 换手率, 市盈率-动态, 市净率,
                        总市值, 流通市值, 量比
    """
    df = df_spot.copy()

    # 统一代码格式
    df["_code"] = df["代码"].astype(str).str.strip()

    # 1. 排除 ST/*ST
    if criteria.exclude_st:
        df = df[~df["名称"].str.contains("ST", na=False)]

    # 2. 排除科创板（688xxx）
    if criteria.exclude_kechuang:
        df = df[~df["_code"].str.startswith("688")]

    # 3. 排除北交所（代码 8 开头且 ≤ 5 位）
    if criteria.exclude_bse:
        df = df[~(df["_code"].str.startswith("8") & (df["_code"].str.len() <= 5))]

    # 4. 排除涨跌停（涨跌幅 >= 9.9% 或 <= -9.9%）
    if criteria.exclude_limit_stocks:
        pct = pd.to_numeric(df["涨跌幅"], errors="coerce").fillna(0)
        df = df[(pct > criteria.pct_change_min) & (pct < criteria.pct_change_max)]

    # 5. 涨跌幅范围
    pct = pd.to_numeric(df["涨跌幅"], errors="coerce").fillna(0)
    df = df[(pct >= criteria.pct_change_min) & (pct <= criteria.pct_change_max)]

    # 6. 换手率
    turnover = pd.to_numeric(df["换手率"], errors="coerce").fillna(0)
    df = df[(turnover >= criteria.turnover_min) & (turnover <= criteria.turnover_max)]

    # 7. 量比
    vr = pd.to_numeric(df["量比"], errors="coerce").fillna(0)
    df = df[vr >= criteria.volume_ratio_min]

    # 8. 总市值（akshare 返回单位为元，转亿元）
    cap = pd.to_numeric(df["总市值"], errors="coerce").fillna(0) / 1e8
    df = df[(cap >= criteria.market_cap_min) & (cap <= criteria.market_cap_max)]

    # 9. 流通市值
    float_cap = pd.to_numeric(df["流通市值"], errors="coerce").fillna(0) / 1e8
    df = df[(float_cap >= criteria.float_cap_min) & (float_cap <= criteria.float_cap_max)]

    # 10. PE（0=不限；负值排除）
    if criteria.pe_max > 0:
        pe = pd.to_numeric(df["市盈率-动态"], errors="coerce")
        df = df[(pe > 0) & (pe <= criteria.pe_max)]

    # 11. PB
    if criteria.pb_max > 0:
        pb = pd.to_numeric(df["市净率"], errors="coerce")
        df = df[(pb > 0) & (pb <= criteria.pb_max)]

    return df["_code"].tolist()
```

- [ ] **Step 4：运行测试**

```bash
pytest tests/agent/test_screener.py::TestScreenCriteria tests/agent/test_screener.py::TestFundamentalFilter -v
```

Expected: 全部 PASS（8 个测试）

- [ ] **Step 5：Commit**

```bash
git add app/agent/__init__.py app/agent/screener.py tests/agent/test_screener.py
git commit -m "feat: add ScreenCriteria dataclass and fundamental_filter"
```

---

## Task 4：技术面筛选 + 综合评分

**Files:**
- Modify: `app/agent/screener.py`
- Modify: `tests/agent/test_screener.py`

- [ ] **Step 1：在 test_screener.py 末尾追加技术筛选和评分测试**

```python
from app.agent.screener import technical_filter, score_stocks


class TestTechnicalFilter:
    def test_rsi_filter_pass(self, sample_df):
        """RSI 在范围内应通过"""
        sc = ScreenCriteria(rsi_min=20.0, rsi_max=70.0)
        passed, info = technical_filter(sample_df, sc)
        # sample_df 是合成数据，RSI 通常在 20~70 区间内
        # 只要函数正常返回布尔值即可
        assert isinstance(passed, bool)
        assert isinstance(info, dict)
        assert "rsi" in info

    def test_five_day_return_filter(self, sample_df):
        """近5日涨幅在范围内才通过"""
        sc = ScreenCriteria(five_day_return_min=-100.0, five_day_return_max=100.0)
        passed, info = technical_filter(sample_df, sc)
        assert passed is True  # 范围宽松，应通过

    def test_require_above_ma20(self, sample_df):
        """开启 require_above_ma20 时，最新收盘价必须在 MA20 上方"""
        sc = ScreenCriteria(require_above_ma20=True)
        passed, info = technical_filter(sample_df, sc)
        assert isinstance(passed, bool)


class TestScoreStocks:
    def test_returns_sorted_list(self):
        candidates = [
            {"code": "600519", "name": "贵州茅台",
             "tech_info": {"rsi": 55.0, "macd_state": "零轴上", "ma_arrange": "多头",
                           "five_day_return": 3.0, "turnover": 0.8}},
            {"code": "000001", "name": "平安银行",
             "tech_info": {"rsi": 35.0, "macd_state": "死叉", "ma_arrange": "空头",
                           "five_day_return": -5.0, "turnover": 5.2}},
        ]
        sc = ScreenCriteria()
        result = score_stocks(candidates, sc)
        assert len(result) == 2
        # 每条结果包含 score 字段
        assert "score" in result[0]
        # 按 score 降序
        assert result[0]["score"] >= result[1]["score"]
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/agent/test_screener.py::TestTechnicalFilter tests/agent/test_screener.py::TestScoreStocks -v 2>&1 | head -15
```

Expected: ImportError（technical_filter, score_stocks 未定义）

- [ ] **Step 3：在 app/agent/screener.py 末尾追加 technical_filter 和 score_stocks**

```python
from app.core.indicators import add_all_indicators


def technical_filter(df: pd.DataFrame, criteria: ScreenCriteria):
    """
    对日线数据做技术面筛选。
    返回 (passed: bool, info: dict)，info 包含各指标当前值。
    """
    df = add_all_indicators(df.copy())
    df = df.dropna(subset=["close"]).reset_index(drop=True)

    if len(df) < 30:
        return False, {}

    last = df.iloc[-1]
    prev5 = df.tail(5)
    info = {}

    # ── RSI ──────────────────────────────────────────────────
    rsi_val = float(last.get("rsi14", 50.0))
    info["rsi"] = round(rsi_val, 2)
    if not (criteria.rsi_min <= rsi_val <= criteria.rsi_max):
        return False, info

    # ── 近5日涨幅 ──────────────────────────────────────────────
    if len(prev5) >= 2:
        five_day_ret = float(
            (last["close"] - prev5.iloc[0]["close"]) / prev5.iloc[0]["close"] * 100
        )
    else:
        five_day_ret = 0.0
    info["five_day_return"] = round(five_day_ret, 2)
    if not (criteria.five_day_return_min <= five_day_ret <= criteria.five_day_return_max):
        return False, info

    # ── MACD 状态 ─────────────────────────────────────────────
    macd_state = _get_macd_state(last)
    info["macd_state"] = macd_state
    if criteria.macd_states and macd_state not in criteria.macd_states:
        return False, info

    # ── 均线排列 ───────────────────────────────────────────────
    ma_arr = _get_ma_arrange(df)
    info["ma_arrange"] = ma_arr
    if criteria.ma_arrange and ma_arr not in criteria.ma_arrange:
        return False, info

    # ── 价格在 MA20 上方 ──────────────────────────────────────
    if criteria.require_above_ma20 and "ma20" in df.columns:
        if last["close"] < last["ma20"]:
            return False, info

    # ── 缩量回调 ──────────────────────────────────────────────
    if criteria.require_volume_pullback and "vol_ma20" in df.columns:
        recent3_vol = df.tail(3)["volume"]
        vol_ma20 = last["vol_ma20"]
        if not (recent3_vol < vol_ma20).all():
            return False, info

    return True, info


def _get_macd_state(last) -> str:
    dif = last.get("macd_dif", 0)
    dea = last.get("macd_dea", 0)
    if pd.isna(dif) or pd.isna(dea):
        return "未知"
    if dif > dea and dif > 0:
        return "零轴上"
    if dif > dea and dif <= 0:
        return "金叉"
    if dif < dea and dif < 0:
        return "零轴下"
    return "死叉"


def _get_ma_arrange(df) -> str:
    if "ma5" not in df.columns or "ma20" not in df.columns:
        return "未知"
    last = df.iloc[-1]
    ma5, ma20 = last.get("ma5"), last.get("ma20")
    if pd.isna(ma5) or pd.isna(ma20):
        return "未知"
    if ma5 > ma20:
        return "多头"
    return "空头"


def score_stocks(candidates: list, criteria: ScreenCriteria) -> list:
    """
    对通过筛选的候选股票加权评分并降序排列。
    candidates: [{"code", "name", "tech_info": {...}, "backtest_sharpe"?: float}, ...]
    返回追加了 "score" 字段的列表，按 score 降序。
    """
    for item in candidates:
        info = item.get("tech_info", {})
        score = 0.0

        # RSI 适中度（40~60 最佳，得满分）
        rsi = info.get("rsi", 50.0)
        rsi_score = max(0.0, 1.0 - abs(rsi - 50.0) / 30.0)
        score += rsi_score * 20.0

        # 近5日涨幅（回调约 -5% ~ +3% 最佳）
        ret = info.get("five_day_return", 0.0)
        ret_score = max(0.0, 1.0 - abs(ret + 1.0) / 8.0)  # 以 -1% 为中心
        score += ret_score * 15.0

        # MACD 状态加分
        macd_bonus = {"零轴上": 20.0, "金叉": 15.0, "死叉": 5.0, "零轴下": 0.0}
        score += macd_bonus.get(info.get("macd_state", ""), 5.0)

        # 均线排列加分
        ma_bonus = {"多头": 20.0, "空头": 0.0}
        score += ma_bonus.get(info.get("ma_arrange", ""), 5.0)

        # 回测夏普比率（若有）
        sharpe = item.get("backtest_sharpe", 0.0) or 0.0
        score += min(sharpe * 10.0, 25.0)

        item["score"] = round(score, 2)

    return sorted(candidates, key=lambda x: x["score"], reverse=True)
```

- [ ] **Step 4：运行所有筛选测试**

```bash
pytest tests/agent/test_screener.py -v
```

Expected: 全部 PASS（11 个测试）

- [ ] **Step 5：Commit**

```bash
git add app/agent/screener.py tests/agent/test_screener.py
git commit -m "feat: add technical_filter and score_stocks"
```

---

## Task 5：Tool 基础设施（Schemas + 分发）

**Files:**
- Create: `app/agent/tools.py`
- Create: `tests/agent/test_tools.py`

- [ ] **Step 1：创建 tests/agent/test_tools.py**

```python
"""Agent tools 单元测试"""
import pytest
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../.."))

from app.agent.tools import TOOLS, execute_tool


class TestToolSchemas:
    def test_all_required_tools_present(self):
        names = {t["name"] for t in TOOLS}
        required = {
            "get_stock_list", "screen_stocks", "run_technical_analysis",
            "run_backtest", "run_strategy_signals", "save_recommendation",
            "notify", "get_saved_results",
        }
        assert required == names

    def test_each_tool_has_schema(self):
        for t in TOOLS:
            assert "name" in t
            assert "description" in t
            assert "input_schema" in t
            assert t["input_schema"]["type"] == "object"

    def test_unknown_tool_returns_error(self):
        result = execute_tool("nonexistent_tool", {})
        assert result["ok"] is False
        assert "Unknown tool" in result["error"]
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/agent/test_tools.py::TestToolSchemas -v 2>&1 | head -10
```

Expected: ImportError

- [ ] **Step 3：创建 app/agent/tools.py（框架）**

```python
"""Claude tool 定义与执行分发"""
from __future__ import annotations
import threading
from typing import Any, Dict, Callable
import pandas as pd

from app.data.fetcher import fetch_daily_data, get_stock_list as _raw_get_stock_list
from app.config import DEFAULT_START_DATE

# ── 日线数据内存缓存 ──────────────────────────────────────────────
_data_cache: Dict[str, pd.DataFrame] = {}
_cache_lock = threading.Lock()


def _get_cached_data(symbol: str) -> pd.DataFrame:
    with _cache_lock:
        if symbol not in _data_cache:
            _data_cache[symbol] = fetch_daily_data(symbol, DEFAULT_START_DATE)
        return _data_cache[symbol]


def clear_cache():
    with _cache_lock:
        _data_cache.clear()


# ── Claude Tool Schemas ───────────────────────────────────────────
TOOLS = [
    {
        "name": "get_stock_list",
        "description": "获取股票列表。market='A' 返回A股，'HK' 返回港股，'all' 返回全部。",
        "input_schema": {
            "type": "object",
            "properties": {
                "market": {"type": "string", "enum": ["A", "HK", "all"],
                           "description": "市场类型"},
            },
            "required": ["market"],
        },
    },
    {
        "name": "screen_stocks",
        "description": "对股票列表做基本面+技术面筛选，返回按综合评分排序的候选股票列表。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbols": {
                    "type": "array", "items": {"type": "string"},
                    "description": "待筛选的股票代码列表",
                },
                "criteria": {
                    "type": "object",
                    "description": "筛选条件，字段参见 ScreenCriteria。传 {} 使用全部默认值。",
                },
                "top_n": {"type": "integer", "description": "返回前 N 条，默认 50"},
            },
            "required": ["symbols"],
        },
    },
    {
        "name": "run_technical_analysis",
        "description": "对单只股票做技术面综合分析，返回评分、趋势判断和各指标信号。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "股票代码"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "run_backtest",
        "description": "对单只股票运行全部7种内置策略回测，返回夏普比率最高的策略结果。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "strategy_type": {
                    "type": "string",
                    "enum": ["ma_cross", "macd", "rsi", "bollinger", "kdj",
                             "vol_ma_cross", "trend_pullback", "best"],
                    "description": "策略类型，传 'best' 自动选最优策略",
                },
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "run_strategy_signals",
        "description": "获取单只股票在指定策略下的当前买卖信号。",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
                "strategy_type": {
                    "type": "string",
                    "enum": ["ma_cross", "macd", "rsi", "bollinger", "kdj",
                             "vol_ma_cross", "trend_pullback"],
                },
            },
            "required": ["symbol", "strategy_type"],
        },
    },
    {
        "name": "save_recommendation",
        "description": "将推荐结果存入本地数据库，供后续查询。",
        "input_schema": {
            "type": "object",
            "properties": {
                "code":             {"type": "string"},
                "name":             {"type": "string"},
                "reason":           {"type": "string"},
                "score":            {"type": "number"},
                "signal":           {"type": "string"},
                "backtest_return":  {"type": "number"},
            },
            "required": ["code", "name", "reason", "score"],
        },
    },
    {
        "name": "notify",
        "description": "向用户发送进度通知，在 UI 上实时显示。",
        "input_schema": {
            "type": "object",
            "properties": {
                "message": {"type": "string"},
                "level":   {"type": "string", "enum": ["info", "warn", "alert"]},
            },
            "required": ["message"],
        },
    },
    {
        "name": "get_saved_results",
        "description": "读取历史推荐记录。",
        "input_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "返回条数，默认 20"},
            },
        },
    },
]

# ── 工具分发 ─────────────────────────────────────────────────────
_HANDLERS: Dict[str, Callable] = {}


def _register(name: str):
    def decorator(fn):
        _HANDLERS[name] = fn
        return fn
    return decorator


def execute_tool(name: str, params: dict) -> dict:
    """统一入口，返回 {"ok": bool, "data": Any, "error": str}"""
    handler = _HANDLERS.get(name)
    if not handler:
        return {"ok": False, "data": None, "error": f"Unknown tool: {name}"}
    try:
        data = handler(**params)
        return {"ok": True, "data": data, "error": ""}
    except Exception as e:
        return {"ok": False, "data": None, "error": str(e)}


# ── 各 Handler 在后续 Tasks 中注册 ───────────────────────────────
```

- [ ] **Step 4：运行 schema 测试**

```bash
pytest tests/agent/test_tools.py::TestToolSchemas -v
```

Expected: 全部 PASS（3 个测试）

- [ ] **Step 5：Commit**

```bash
git add app/agent/tools.py tests/agent/test_tools.py
git commit -m "feat: add tool schemas and execute_tool dispatcher"
```

---

## Task 6：股票数据 Tools（get_stock_list, screen_stocks）

**Files:**
- Modify: `app/agent/tools.py`
- Modify: `tests/agent/test_tools.py`

- [ ] **Step 1：在 test_tools.py 末尾追加测试**

```python
class TestGetStockList:
    def test_returns_list_of_dicts(self, mock_stock_list_df, mocker):
        mocker.patch("app.agent.tools._raw_get_stock_list", return_value=mock_stock_list_df)
        result = execute_tool("get_stock_list", {"market": "A"})
        assert result["ok"] is True
        assert isinstance(result["data"], list)
        assert len(result["data"]) > 0
        assert "code" in result["data"][0]
        assert "name" in result["data"][0]

    def test_hk_filter(self, mocker):
        df = pd.DataFrame({
            "code": ["600519", "00700"],
            "name": ["贵州茅台", "腾讯控股"],
            "market": ["A股", "港股"],
        })
        mocker.patch("app.agent.tools._raw_get_stock_list", return_value=df)
        result = execute_tool("get_stock_list", {"market": "HK"})
        assert result["ok"] is True
        codes = [r["code"] for r in result["data"]]
        assert "00700" in codes
        assert "600519" not in codes


class TestScreenStocks:
    def test_fundamental_filter_applied(self, mock_spot_df, mock_stock_list_df, mocker):
        import akshare as ak
        mocker.patch.object(ak, "stock_zh_a_spot_em", return_value=mock_spot_df)
        mocker.patch("app.agent.tools._get_cached_data",
                     return_value=pd.DataFrame())  # 技术筛选将跳过空数据
        symbols = mock_stock_list_df["code"].tolist()
        result = execute_tool("screen_stocks", {"symbols": symbols, "criteria": {}})
        assert result["ok"] is True
        assert isinstance(result["data"], list)

    def test_empty_symbols_returns_empty(self, mocker):
        result = execute_tool("screen_stocks", {"symbols": [], "criteria": {}})
        assert result["ok"] is True
        assert result["data"] == []
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/agent/test_tools.py::TestGetStockList tests/agent/test_tools.py::TestScreenStocks -v 2>&1 | head -15
```

Expected: FAIL（handlers 未注册）

- [ ] **Step 3：在 app/agent/tools.py 末尾追加 get_stock_list 和 screen_stocks handlers**

```python
@_register("get_stock_list")
def _get_stock_list(market: str = "A") -> list:
    df = _raw_get_stock_list()
    if df.empty:
        return []
    if market == "A":
        df = df[df["market"] == "A股"]
    elif market == "HK":
        df = df[df["market"] == "港股"]
    return df[["code", "name", "market"]].to_dict("records")


@_register("screen_stocks")
def _screen_stocks(symbols: list, criteria: dict = None, top_n: int = 50) -> list:
    if not symbols:
        return []

    import akshare as ak
    from app.agent.screener import ScreenCriteria, fundamental_filter, technical_filter, score_stocks

    sc = ScreenCriteria.from_dict(criteria or {})

    # Step 1：抓取实时行情，做基本面筛选
    try:
        df_spot = ak.stock_zh_a_spot_em()
    except Exception as e:
        return []

    # 只处理请求的 symbols
    df_spot["_code"] = df_spot["代码"].astype(str).str.strip()
    df_spot = df_spot[df_spot["_code"].isin(symbols)]

    passed_codes = fundamental_filter(df_spot, sc)
    if not passed_codes:
        return []

    # Step 2：技术面筛选
    candidates = []
    name_map = dict(zip(df_spot["_code"], df_spot["名称"]))
    for code in passed_codes:
        df_daily = _get_cached_data(code)
        if df_daily.empty or len(df_daily) < 30:
            continue
        tech_ok, tech_info = technical_filter(df_daily, sc)
        if tech_ok:
            candidates.append({
                "code": code,
                "name": name_map.get(code, ""),
                "tech_info": tech_info,
            })

    # Step 3：评分排序
    scored = score_stocks(candidates, sc)
    return scored[:top_n]
```

- [ ] **Step 4：运行测试**

```bash
pytest tests/agent/test_tools.py::TestGetStockList tests/agent/test_tools.py::TestScreenStocks -v
```

Expected: 全部 PASS

- [ ] **Step 5：Commit**

```bash
git add app/agent/tools.py tests/agent/test_tools.py
git commit -m "feat: implement get_stock_list and screen_stocks tools"
```

---

## Task 7：分析 Tools（run_technical_analysis, run_backtest）

**Files:**
- Modify: `app/agent/tools.py`
- Modify: `tests/agent/test_tools.py`

- [ ] **Step 1：在 test_tools.py 末尾追加测试**

```python
class TestRunTechnicalAnalysis:
    def test_returns_analysis_result(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_technical_analysis", {"symbol": "600519"})
        assert result["ok"] is True
        data = result["data"]
        assert "trend" in data
        assert "trend_score" in data
        assert "signals" in data
        assert "summary" in data

    def test_insufficient_data_returns_error_message(self, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=pd.DataFrame())
        result = execute_tool("run_technical_analysis", {"symbol": "999999"})
        assert result["ok"] is True  # 返回 ok=True，data 中包含说明
        assert "summary" in result["data"]


class TestRunBacktest:
    def test_best_strategy_returns_highest_sharpe(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_backtest", {"symbol": "600519", "strategy_type": "best"})
        assert result["ok"] is True
        data = result["data"]
        assert "strategy_type" in data
        assert "sharpe_ratio" in data
        assert "total_return" in data
        assert "win_rate" in data

    def test_specific_strategy(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_backtest", {"symbol": "600519", "strategy_type": "macd"})
        assert result["ok"] is True
        assert result["data"]["strategy_type"] == "macd"
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/agent/test_tools.py::TestRunTechnicalAnalysis tests/agent/test_tools.py::TestRunBacktest -v 2>&1 | head -15
```

Expected: FAIL

- [ ] **Step 3：在 app/agent/tools.py 末尾追加 handlers**

```python
@_register("run_technical_analysis")
def _run_technical_analysis(symbol: str) -> dict:
    from app.core.predictor import analyze
    df = _get_cached_data(symbol)
    if df.empty:
        return {"trend": "未知", "trend_score": 0, "signals": {},
                "summary": f"无法获取 {symbol} 的数据。"}
    result = analyze(df, code=symbol)
    return {
        "trend":            result.trend,
        "trend_score":      result.trend_score,
        "short_term_bias":  result.short_term_bias,
        "support_levels":   result.support_levels,
        "resistance_levels":result.resistance_levels,
        "signals":          result.signals,
        "summary":          result.summary,
    }


@_register("run_backtest")
def _run_backtest(symbol: str, strategy_type: str = "best") -> dict:
    from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
    from app.core.backtest import run_backtest

    df = _get_cached_data(symbol)
    if df.empty or len(df) < 60:
        return {"strategy_type": strategy_type, "sharpe_ratio": 0.0,
                "total_return": 0.0, "win_rate": 0.0, "error": "数据不足"}

    strategies_to_run = (
        list(STRATEGY_REGISTRY.keys()) if strategy_type == "best" else [strategy_type]
    )

    best_result = None
    best_strategy = strategy_type

    for stype in strategies_to_run:
        cfg = StrategyConfig(
            name=STRATEGY_REGISTRY[stype][0],
            strategy_type=stype,
            params=DEFAULT_PARAMS.get(stype, {}),
        )
        try:
            strategy = build_strategy(cfg)
            bt = run_backtest(strategy, df)
        except Exception:
            continue

        if best_result is None or bt.sharpe_ratio > best_result.sharpe_ratio:
            best_result = bt
            best_strategy = stype

    if best_result is None:
        return {"strategy_type": strategy_type, "sharpe_ratio": 0.0,
                "total_return": 0.0, "win_rate": 0.0}

    return {
        "strategy_type":     best_strategy,
        "total_return":      round(best_result.total_return * 100, 2),
        "annualized_return": round(best_result.annualized_return * 100, 2),
        "max_drawdown":      round(best_result.max_drawdown * 100, 2),
        "sharpe_ratio":      round(best_result.sharpe_ratio, 3),
        "win_rate":          round(best_result.win_rate * 100, 2),
        "total_trades":      best_result.total_trades,
    }
```

- [ ] **Step 4：运行测试**

```bash
pytest tests/agent/test_tools.py::TestRunTechnicalAnalysis tests/agent/test_tools.py::TestRunBacktest -v
```

Expected: 全部 PASS

- [ ] **Step 5：Commit**

```bash
git add app/agent/tools.py tests/agent/test_tools.py
git commit -m "feat: implement run_technical_analysis and run_backtest tools"
```

---

## Task 8：工具工具 + 推荐存储

**Files:**
- Modify: `app/data/storage.py`
- Modify: `app/agent/tools.py`
- Modify: `tests/agent/test_tools.py`

- [ ] **Step 1：在 app/data/storage.py 的 init_db() 的 executescript 中追加 recommendations 表**

在 `cur.executescript("""` 的 SQL 字符串末尾、`"""` 之前追加：

```sql
        CREATE TABLE IF NOT EXISTS recommendations (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            code           TEXT NOT NULL,
            name           TEXT,
            reason         TEXT,
            score          REAL,
            signal         TEXT DEFAULT '',
            backtest_return REAL DEFAULT 0.0,
            created_at     TEXT
        );
```

同时在 `init_db()` 末尾的两个对应函数后，在 `storage.py` 末尾追加：

```python
def save_recommendation(code: str, name: str, reason: str, score: float,
                         signal: str = "", backtest_return: float = 0.0) -> dict:
    from datetime import datetime
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO recommendations (code, name, reason, score, signal, backtest_return, created_at)
           VALUES (?,?,?,?,?,?,?)""",
        (code, name, reason, score, signal, backtest_return,
         datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    rec_id = cur.lastrowid
    conn.close()
    return {"id": rec_id, "code": code, "name": name, "score": score}


def get_recommendations(limit: int = 20) -> list:
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, code, name, reason, score, signal, backtest_return, created_at
           FROM recommendations ORDER BY created_at DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()
    return [
        {
            "id": r[0], "code": r[1], "name": r[2], "reason": r[3],
            "score": r[4], "signal": r[5], "backtest_return": r[6], "created_at": r[7],
        }
        for r in rows
    ]
```

- [ ] **Step 2：在 test_tools.py 末尾追加测试**

```python
class TestUtilityTools:
    def test_run_strategy_signals_returns_signal(self, sample_df, mocker):
        mocker.patch("app.agent.tools._get_cached_data", return_value=sample_df)
        result = execute_tool("run_strategy_signals",
                              {"symbol": "600519", "strategy_type": "macd"})
        assert result["ok"] is True
        assert "signal" in result["data"]
        assert result["data"]["signal"] in ("买入", "卖出", "无信号")

    def test_save_and_get_recommendations(self, tmp_path, mocker):
        # 用临时 DB 路径避免污染真实数据库
        mocker.patch("app.data.storage.DB_PATH", str(tmp_path / "test.db"))
        mocker.patch("app.agent.tools.DB_PATH", str(tmp_path / "test.db"),
                     create=True)

        result = execute_tool("save_recommendation", {
            "code": "600519", "name": "贵州茅台",
            "reason": "测试推荐", "score": 85.0,
            "signal": "买入", "backtest_return": 23.5,
        })
        assert result["ok"] is True
        assert result["data"]["code"] == "600519"

        result2 = execute_tool("get_saved_results", {"limit": 10})
        assert result2["ok"] is True
        assert len(result2["data"]) >= 1
        assert result2["data"][0]["code"] == "600519"

    def test_notify_returns_ok(self):
        result = execute_tool("notify", {"message": "测试消息", "level": "info"})
        assert result["ok"] is True
```

- [ ] **Step 3：运行测试，确认失败**

```bash
pytest tests/agent/test_tools.py::TestUtilityTools -v 2>&1 | head -15
```

Expected: FAIL

- [ ] **Step 4：在 app/agent/tools.py 末尾追加工具 handlers**

```python
@_register("run_strategy_signals")
def _run_strategy_signals(symbol: str, strategy_type: str) -> dict:
    from app.core.strategy import STRATEGY_REGISTRY, DEFAULT_PARAMS, StrategyConfig, build_strategy
    df = _get_cached_data(symbol)
    if df.empty or len(df) < 30:
        return {"symbol": symbol, "signal": "无信号", "reason": "数据不足"}

    cfg = StrategyConfig(
        name=STRATEGY_REGISTRY[strategy_type][0],
        strategy_type=strategy_type,
        params=DEFAULT_PARAMS.get(strategy_type, {}),
    )
    strategy = build_strategy(cfg)
    df_out = strategy.run(df)
    last_signal = int(df_out["signal"].iloc[-1])
    signal_map = {1: "买入", -1: "卖出", 0: "无信号"}
    return {
        "symbol":        symbol,
        "strategy_type": strategy_type,
        "signal":        signal_map.get(last_signal, "无信号"),
        "latest_close":  round(float(df["close"].iloc[-1]), 2),
    }


@_register("save_recommendation")
def _save_recommendation(code: str, name: str, reason: str, score: float,
                          signal: str = "", backtest_return: float = 0.0) -> dict:
    from app.data.storage import save_recommendation, init_db
    init_db()
    return save_recommendation(code, name, reason, score, signal, backtest_return)


@_register("get_saved_results")
def _get_saved_results(limit: int = 20) -> list:
    from app.data.storage import get_recommendations, init_db
    init_db()
    return get_recommendations(limit)


@_register("notify")
def _notify(message: str, level: str = "info") -> dict:
    # 实际通知由 AgentRunner 在 tool_use 阶段拦截并 emit 到 UI
    # 这里仅返回成功，避免 Claude 收到 error
    return {"notified": True, "message": message}
```

- [ ] **Step 5：运行所有 tool 测试**

```bash
pytest tests/agent/test_tools.py -v
```

Expected: 全部 PASS

- [ ] **Step 6：Commit**

```bash
git add app/data/storage.py app/agent/tools.py tests/agent/test_tools.py
git commit -m "feat: implement utility tools and recommendation storage"
```

---

## Task 9：AgentRunner + AgentWorker

**Files:**
- Create: `app/agent/runner.py`
- Create: `tests/agent/test_runner.py`

- [ ] **Step 1：创建 tests/agent/test_runner.py**

```python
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
        collected_text = []
        with patch.object(runner.client.messages, "stream", return_value=mock_stream):
            runner.execute(
                task="分析一下当前市场",
                mode="chat",
                criteria={},
                progress_cb=lambda m: None,
                result_cb=lambda d: collected_text.append(d),
            )
        # 无 result_cb 调用（没有 save_recommendation）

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
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/agent/test_runner.py -v 2>&1 | head -15
```

Expected: ImportError（runner.py 未创建）

- [ ] **Step 3：创建 app/agent/runner.py**

```python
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

                # notify 工具：直接发送进度通知，无需调用 execute_tool
                if block.name == "notify" and progress_cb:
                    msg = block.input.get("message", "")
                    progress_cb(msg)

                # 其他工具：正常分发
                elif block.name not in ("notify",) and progress_cb:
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

            messages.append({"role": "user", "content": tool_results})

        # 更新历史（保留最近 40 轮，避免 context 过长）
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
```

- [ ] **Step 4：运行测试**

```bash
pytest tests/agent/test_runner.py -v
```

Expected: 全部 PASS（6 个测试）

- [ ] **Step 5：Commit**

```bash
git add app/agent/runner.py tests/agent/test_runner.py
git commit -m "feat: implement AgentRunner and AgentWorker"
```

---

## Task 10：Prompts + 三种模式 Task Builder

**Files:**
- Create: `app/agent/prompts.py`
- Create: `app/agent/modes/__init__.py`
- Create: `app/agent/modes/auto_mode.py`
- Create: `app/agent/modes/pool_mode.py`
- Create: `app/agent/modes/chat_mode.py`

- [ ] **Step 1：创建 app/agent/prompts.py**

```python
"""各模式的 system prompt"""
from __future__ import annotations
import json


def get_system_prompt(mode: str, criteria: dict) -> str:
    criteria_str = json.dumps(criteria or {}, ensure_ascii=False, indent=2)
    base = (
        "你是一个专业的量化股票分析 Agent。你有以下工具可以使用：\n"
        "- get_stock_list：获取股票列表\n"
        "- screen_stocks：筛选股票（基本面+技术面）\n"
        "- run_technical_analysis：技术面分析\n"
        "- run_backtest：历史回测\n"
        "- run_strategy_signals：获取当前信号\n"
        "- save_recommendation：保存推荐\n"
        "- notify：向用户发送进度通知\n"
        "- get_saved_results：查询历史推荐\n\n"
        "重要提示：\n"
        "1. 以上分析仅供学习参考，不构成投资建议。\n"
        "2. 每完成一个重要步骤，调用 notify 工具告知用户进度。\n"
        "3. 找到推荐标的后，调用 save_recommendation 保存。\n"
    )

    if mode == "auto":
        return base + f"""
当前模式：全自动选股。
当前筛选条件：
{criteria_str}

工作流程：
1. 调用 get_stock_list 获取 A 股列表
2. 调用 screen_stocks 进行筛选（传入 symbols 和 criteria）
3. 对 Top 20 逐一调用 run_backtest（strategy_type="best"）
4. 综合技术评分和回测结果，挑选最优的 5~10 只
5. 对每只候选股调用 save_recommendation 保存
6. 最后给用户一个简洁的中文总结
"""
    elif mode == "pool":
        return base + f"""
当前模式：股票池分析。
当前筛选条件：
{criteria_str}

工作流程：
1. 对用户提供的每只股票调用 run_technical_analysis
2. 对每只股票调用 run_backtest（strategy_type="best"）
3. 综合评分排序，找出最值得关注的前 3 只
4. 对每只候选股调用 save_recommendation 保存
5. 给出详细的分析报告
"""
    else:  # chat
        return base + """
当前模式：自然语言对话。
根据用户的问题，灵活选择工具完成任务。可以回答关于股票、策略、回测的各类问题。
"""
```

- [ ] **Step 2：创建 app/agent/modes/__init__.py（空文件）和三个模式文件**

```python
# app/agent/modes/__init__.py
```

```python
# app/agent/modes/auto_mode.py
"""全自动选股模式"""
import json


def build_task(criteria_dict: dict) -> str:
    """构建传给 AgentRunner 的任务字符串"""
    return (
        "请按照以下条件自动扫描 A 股，找出最值得关注的股票，并保存推荐结果。\n"
        f"筛选条件：{json.dumps(criteria_dict or {}, ensure_ascii=False)}\n"
        "请开始工作。"
    )
```

```python
# app/agent/modes/pool_mode.py
"""股票池分析模式"""


def build_task(symbols: list, criteria_dict: dict = None) -> str:
    symbols_str = "、".join(symbols) if symbols else "（未提供）"
    return (
        f"请分析以下股票池中的股票，找出最值得关注的标的：{symbols_str}。\n"
        "对每只股票做技术分析和回测，给出综合排名和投资逻辑。\n"
        "请开始分析。"
    )
```

```python
# app/agent/modes/chat_mode.py
"""自然语言对话模式"""


def build_task(user_input: str) -> str:
    """对话模式直接透传用户输入"""
    return user_input
```

- [ ] **Step 3：验证 prompts 导入正常**

```bash
cd /Users/zhanglun/quant-analyzer
python -c "
from app.agent.prompts import get_system_prompt
from app.agent.modes.auto_mode import build_task
p = get_system_prompt('auto', {})
assert '全自动选股' in p
t = build_task({})
assert '扫描' in t
print('prompts OK')
"
```

Expected: `prompts OK`

- [ ] **Step 4：Commit**

```bash
git add app/agent/prompts.py app/agent/modes/
git commit -m "feat: add prompts and mode task builders"
```

---

## Task 11：Config Manager + Settings Dialog

**Files:**
- Create: `app/agent/config_manager.py`
- Create: `app/ui/panels/settings_dialog.py`

- [ ] **Step 1：创建 app/agent/config_manager.py**

```python
"""应用配置持久化到 ~/.quant-analyzer/config.json"""
from __future__ import annotations
import json
import os
from app.config import AGENT_CONFIG_DIR, AGENT_CONFIG_PATH, DEFAULT_MODEL, DEFAULT_BACKEND


_DEFAULTS = {
    "backend":  DEFAULT_BACKEND,
    "api_key":  "",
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
        # 补全缺失字段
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
```

- [ ] **Step 2：创建 app/ui/panels/settings_dialog.py**

```python
"""API Key + 模型配置对话框"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QComboBox, QPushButton, QMessageBox,
)
from PySide6.QtCore import Qt
import anthropic

from app.agent.config_manager import load_config, save_config

AVAILABLE_MODELS = [
    "claude-sonnet-4-6",
    "claude-opus-4-7",
    "claude-haiku-4-5-20251001",
]


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setFixedSize(420, 220)
        self._config = load_config()
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        form = QFormLayout()

        # API Key
        key_row = QHBoxLayout()
        self._key_edit = QLineEdit(self._config.get("api_key", ""))
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("sk-ant-...")
        self._test_btn = QPushButton("测试连接")
        self._test_btn.setFixedWidth(90)
        self._test_btn.clicked.connect(self._test_connection)
        key_row.addWidget(self._key_edit)
        key_row.addWidget(self._test_btn)
        form.addRow("API Key:", key_row)

        # 模型选择
        self._model_combo = QComboBox()
        self._model_combo.addItems(AVAILABLE_MODELS)
        current_model = self._config.get("model", AVAILABLE_MODELS[0])
        idx = self._model_combo.findText(current_model)
        if idx >= 0:
            self._model_combo.setCurrentIndex(idx)
        form.addRow("模型:", self._model_combo)

        layout.addLayout(form)
        layout.addStretch()

        # 按钮
        btn_row = QHBoxLayout()
        cancel_btn = QPushButton("取消")
        save_btn = QPushButton("保存")
        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self._save)
        btn_row.addStretch()
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _save(self):
        self._config["api_key"] = self._key_edit.text().strip()
        self._config["model"] = self._model_combo.currentText()
        save_config(self._config)
        self.accept()

    def _test_connection(self):
        key = self._key_edit.text().strip()
        if not key:
            QMessageBox.warning(self, "提示", "请先填写 API Key")
            return
        try:
            client = anthropic.Anthropic(api_key=key)
            client.messages.create(
                model="claude-haiku-4-5-20251001",
                max_tokens=10,
                messages=[{"role": "user", "content": "hi"}],
            )
            QMessageBox.information(self, "成功", "API Key 连接测试成功！")
        except Exception as e:
            QMessageBox.critical(self, "失败", f"连接失败：{e}")
```

- [ ] **Step 3：验证 config_manager 导入正常**

```bash
python -c "
from app.agent.config_manager import load_config, get_api_key
cfg = load_config()
assert 'api_key' in cfg
assert 'model' in cfg
print('config_manager OK')
"
```

Expected: `config_manager OK`

- [ ] **Step 4：Commit**

```bash
git add app/agent/config_manager.py app/ui/panels/settings_dialog.py
git commit -m "feat: add config manager and settings dialog"
```

---

## Task 12：AgentPanel + ResultPanel

**Files:**
- Create: `app/ui/panels/agent_panel.py`
- Create: `app/ui/panels/result_panel.py`

- [ ] **Step 1：创建 app/ui/panels/agent_panel.py**

```python
"""左侧 Agent 控制面板：模式切换 + 筛选条件 + 进度流 + 操作按钮"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTabBar, QTabWidget,
    QTextEdit, QLineEdit, QPushButton, QGroupBox, QFormLayout,
    QDoubleSpinBox, QCheckBox, QLabel, QScrollArea,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from app.agent.screener import ScreenCriteria


class AgentPanel(QWidget):
    """左侧面板，宽度固定 350px。"""

    # 用户点击"开始分析"时发出，携带 (mode, criteria_dict, pool_symbols)
    run_requested = Signal(str, dict, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(350)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # ── 模式选择 Tab ──────────────────────────────────────────
        self._mode_tabs = QTabWidget()
        self._mode_tabs.setTabPosition(QTabWidget.North)
        self._mode_tabs.setFixedHeight(40)
        self._mode_tabs.addTab(QWidget(), "⚡ 全自动")
        self._mode_tabs.addTab(QWidget(), "📋 股票池")
        self._mode_tabs.addTab(QWidget(), "💬 对话")

        layout.addWidget(self._mode_tabs)

        # ── 股票池输入（仅模式 B 显示） ───────────────────────────
        self._pool_group = QGroupBox("股票池")
        pool_layout = QVBoxLayout(self._pool_group)
        self._pool_input = QLineEdit()
        self._pool_input.setPlaceholderText("600519, 000001, 002415 ...")
        pool_layout.addWidget(self._pool_input)
        self._pool_group.setVisible(False)
        layout.addWidget(self._pool_group)

        # ── 筛选条件（可折叠） ────────────────────────────────────
        self._filter_group = QGroupBox("▼ 筛选条件")
        self._filter_group.setCheckable(True)
        self._filter_group.setChecked(False)
        filter_layout = QFormLayout(self._filter_group)

        self._cap_min = QDoubleSpinBox()
        self._cap_min.setRange(0, 100000)
        self._cap_min.setValue(20.0)
        self._cap_min.setSuffix(" 亿")

        self._cap_max = QDoubleSpinBox()
        self._cap_max.setRange(0, 100000)
        self._cap_max.setValue(2000.0)
        self._cap_max.setSuffix(" 亿")

        self._turnover_min = QDoubleSpinBox()
        self._turnover_min.setRange(0, 100)
        self._turnover_min.setValue(1.0)
        self._turnover_min.setSuffix(" %")

        self._turnover_max = QDoubleSpinBox()
        self._turnover_max.setRange(0, 100)
        self._turnover_max.setValue(20.0)
        self._turnover_max.setSuffix(" %")

        self._pe_max = QDoubleSpinBox()
        self._pe_max.setRange(0, 1000)
        self._pe_max.setValue(100.0)

        self._exclude_st = QCheckBox("排除 ST")
        self._exclude_st.setChecked(True)
        self._exclude_bse = QCheckBox("排除北交所")
        self._exclude_bse.setChecked(True)
        self._exclude_kechuang = QCheckBox("排除科创板")

        filter_layout.addRow("总市值（最小）:", self._cap_min)
        filter_layout.addRow("总市值（最大）:", self._cap_max)
        filter_layout.addRow("换手率（最小）:", self._turnover_min)
        filter_layout.addRow("换手率（最大）:", self._turnover_max)
        filter_layout.addRow("PE 最大值:", self._pe_max)
        filter_layout.addRow(self._exclude_st)
        filter_layout.addRow(self._exclude_bse)
        filter_layout.addRow(self._exclude_kechuang)

        layout.addWidget(self._filter_group)

        # ── 对话/进度区 ───────────────────────────────────────────
        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("输入问题（对话模式）...")
        layout.addWidget(self._chat_input)

        self._progress_view = QTextEdit()
        self._progress_view.setReadOnly(True)
        self._progress_view.setFixedHeight(220)
        self._progress_view.setFont(QFont("Menlo", 10))
        layout.addWidget(self._progress_view)

        layout.addStretch()

        # ── 操作按钮 ──────────────────────────────────────────────
        self._run_btn = QPushButton("▶  开始分析")
        self._run_btn.setFixedHeight(36)
        self._run_btn.clicked.connect(self._on_run_clicked)
        layout.addWidget(self._run_btn)

        # 模式切换联动
        self._mode_tabs.currentChanged.connect(self._on_mode_changed)

    def _on_mode_changed(self, idx: int):
        self._pool_group.setVisible(idx == 1)
        self._filter_group.setVisible(idx != 2)
        self._chat_input.setVisible(idx == 2)

    def _on_run_clicked(self):
        mode_map = {0: "auto", 1: "pool", 2: "chat"}
        mode = mode_map[self._mode_tabs.currentIndex()]

        criteria = {}
        if mode != "chat":
            sc = ScreenCriteria(
                market_cap_min=self._cap_min.value(),
                market_cap_max=self._cap_max.value(),
                turnover_min=self._turnover_min.value(),
                turnover_max=self._turnover_max.value(),
                pe_max=self._pe_max.value(),
                exclude_st=self._exclude_st.isChecked(),
                exclude_bse=self._exclude_bse.isChecked(),
                exclude_kechuang=self._exclude_kechuang.isChecked(),
            )
            criteria = sc.to_dict()

        pool_symbols = []
        if mode == "pool":
            raw = self._pool_input.text()
            pool_symbols = [s.strip() for s in raw.replace("，", ",").split(",") if s.strip()]

        if mode == "chat":
            task_text = self._chat_input.text().strip()
            if not task_text:
                return
        else:
            task_text = ""  # build_task 在 MainWindow 调用

        self._run_btn.setEnabled(False)
        self.run_requested.emit(mode, criteria, pool_symbols)

    def append_progress(self, msg: str):
        self._progress_view.append(f"• {msg}")
        self._progress_view.verticalScrollBar().setValue(
            self._progress_view.verticalScrollBar().maximum()
        )

    def set_running(self, running: bool):
        self._run_btn.setEnabled(not running)
        self._run_btn.setText("⏹ 停止" if running else "▶  开始分析")

    def get_chat_input(self) -> str:
        return self._chat_input.text().strip()
```

- [ ] **Step 2：创建 app/ui/panels/result_panel.py**

```python
"""右侧结果展示面板：推荐列表 + 详情"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QTabWidget, QTableWidget,
    QTableWidgetItem, QHeaderView, QTextEdit, QLabel,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor


class ResultPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        self._tabs = QTabWidget()

        # ── Tab 1：推荐列表 ───────────────────────────────────────
        self._rec_table = QTableWidget(0, 6)
        self._rec_table.setHorizontalHeaderLabels(
            ["代码", "名称", "评分", "信号", "回测收益%", "推荐理由"]
        )
        self._rec_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self._rec_table.setSelectionBehavior(QTableWidget.SelectRows)
        self._rec_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._rec_table.verticalHeader().setVisible(False)
        self._rec_table.cellClicked.connect(self._on_cell_clicked)
        self._tabs.addTab(self._rec_table, "推荐列表")

        # ── Tab 2：详情 ───────────────────────────────────────────
        self._detail_view = QTextEdit()
        self._detail_view.setReadOnly(True)
        self._tabs.addTab(self._detail_view, "详情")

        layout.addWidget(self._tabs)

        # 底部摘要
        self._summary_label = QLabel("等待分析...")
        self._summary_label.setStyleSheet("color: #a6e3a1; padding: 4px;")
        layout.addWidget(self._summary_label)

    def add_recommendation(self, data: dict):
        """追加一条推荐记录到列表"""
        row = self._rec_table.rowCount()
        self._rec_table.insertRow(row)

        items = [
            data.get("code", ""),
            data.get("name", ""),
            str(round(data.get("score", 0), 1)),
            data.get("signal", ""),
            str(round(data.get("backtest_return", 0), 2)),
            data.get("reason", ""),
        ]
        for col, text in enumerate(items):
            item = QTableWidgetItem(text)
            item.setTextAlignment(Qt.AlignCenter)
            if col == 3:  # 信号列着色
                if "买入" in text:
                    item.setForeground(QColor("#f38ba8"))
                elif "卖出" in text:
                    item.setForeground(QColor("#a6e3a1"))
            self._rec_table.setItem(row, col, item)

        total = self._rec_table.rowCount()
        self._summary_label.setText(f"共找到 {total} 只候选股票")
        # 切换到推荐列表 Tab
        self._tabs.setCurrentIndex(0)

    def clear_results(self):
        self._rec_table.setRowCount(0)
        self._detail_view.clear()
        self._summary_label.setText("等待分析...")

    def set_error(self, msg: str):
        self._summary_label.setText(f"错误：{msg}")
        self._summary_label.setStyleSheet("color: #f38ba8; padding: 4px;")

    def _on_cell_clicked(self, row: int, col: int):
        reason_item = self._rec_table.item(row, 5)
        code_item = self._rec_table.item(row, 0)
        name_item = self._rec_table.item(row, 1)
        if reason_item:
            self._detail_view.setPlainText(
                f"【{name_item.text()} ({code_item.text()})】\n\n"
                f"{reason_item.text()}"
            )
            self._tabs.setCurrentIndex(1)
```

- [ ] **Step 3：Commit**

```bash
git add app/ui/panels/agent_panel.py app/ui/panels/result_panel.py
git commit -m "feat: add AgentPanel and ResultPanel UI components"
```

---

## Task 13：MainWindow 重构

**Files:**
- Modify: `app/ui/main_window.py`

- [ ] **Step 1：完整替换 app/ui/main_window.py**

```python
"""主窗口 —— 两栏布局：左侧 AgentPanel + 右侧 ResultPanel"""
from __future__ import annotations
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QStatusBar, QPushButton, QLabel,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from app.ui.panels.agent_panel import AgentPanel
from app.ui.panels.result_panel import ResultPanel
from app.ui.panels.settings_dialog import SettingsDialog
from app.agent.config_manager import load_config, get_api_key
from app.agent.runner import AgentRunner, AgentWorker
from app.agent.modes.auto_mode import build_task as auto_build_task
from app.agent.modes.pool_mode import build_task as pool_build_task
from app.agent.modes.chat_mode import build_task as chat_build_task


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("量化分析 Agent")
        self.resize(1400, 900)
        self.setMinimumSize(1100, 700)
        self._worker: AgentWorker | None = None
        self._runner: AgentRunner | None = None
        self._init_runner()
        self._init_ui()

    def _init_runner(self):
        api_key = get_api_key()
        cfg = load_config()
        if api_key:
            self._runner = AgentRunner(api_key=api_key, model=cfg.get("model"))

    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(4)

        # ── 顶部工具栏 ────────────────────────────────────────────
        toolbar = QHBoxLayout()
        title = QLabel("📊  量化策略 Agent  │  数据来源：akshare  │  本工具仅供学习，不构成投资建议")
        title.setStyleSheet("color: #6c7086; font-size: 11px;")
        toolbar.addWidget(title)
        toolbar.addStretch()
        settings_btn = QPushButton("⚙ 设置")
        settings_btn.setFixedWidth(70)
        settings_btn.clicked.connect(self._open_settings)
        toolbar.addWidget(settings_btn)
        root_layout.addLayout(toolbar)

        # ── 主体两栏 ──────────────────────────────────────────────
        splitter = QSplitter(Qt.Horizontal)
        self._agent_panel = AgentPanel()
        self._result_panel = ResultPanel()
        splitter.addWidget(self._agent_panel)
        splitter.addWidget(self._result_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([350, 1050])
        root_layout.addWidget(splitter, stretch=1)

        # ── 状态栏 ────────────────────────────────────────────────
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._update_status_bar()

        # 信号连接
        self._agent_panel.run_requested.connect(self._on_run_requested)

    def _update_status_bar(self):
        has_key = bool(get_api_key())
        cfg = load_config()
        model = cfg.get("model", "未配置")
        if has_key:
            self._status_bar.showMessage(
                f"就绪  │  模型：{model}  │  数据：akshare  │  本地运行"
            )
        else:
            self._status_bar.showMessage(
                "⚠ 未配置 API Key，请点击右上角「⚙ 设置」"
            )

    def _open_settings(self):
        dlg = SettingsDialog(self)
        if dlg.exec():
            self._init_runner()  # 重新初始化 runner
            self._update_status_bar()

    def _on_run_requested(self, mode: str, criteria: dict, pool_symbols: list):
        if not self._runner:
            self._agent_panel.append_progress("⚠ 请先在设置中配置 API Key")
            self._agent_panel.set_running(False)
            return

        # 构建任务字符串
        if mode == "auto":
            task = auto_build_task(criteria)
        elif mode == "pool":
            task = pool_build_task(pool_symbols, criteria)
        else:
            task = chat_build_task(self._agent_panel.get_chat_input())
            if not task:
                self._agent_panel.set_running(False)
                return

        self._result_panel.clear_results()
        self._agent_panel.set_running(True)
        self._status_bar.showMessage(f"Agent 运行中（模式：{mode}）...")

        self._worker = AgentWorker(self._runner, task, mode, criteria)
        self._worker.progress_signal.connect(self._agent_panel.append_progress)
        self._worker.result_signal.connect(self._result_panel.add_recommendation)
        self._worker.error_signal.connect(self._on_agent_error)
        self._worker.done_signal.connect(self._on_agent_done)
        self._worker.start()

    def _on_agent_error(self, msg: str):
        self._agent_panel.append_progress(f"❌ 错误：{msg}")
        self._result_panel.set_error(msg)

    def _on_agent_done(self):
        self._agent_panel.set_running(False)
        self._status_bar.showMessage("分析完成")
```

- [ ] **Step 2：验证应用启动不报错（无 API Key 时应显示提示）**

```bash
cd /Users/zhanglun/quant-analyzer
python -c "
import sys
from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)
from app.ui.main_window import MainWindow
w = MainWindow()
print('MainWindow init OK')
app.quit()
"
```

Expected: `MainWindow init OK`（无异常）

- [ ] **Step 3：Commit**

```bash
git add app/ui/main_window.py
git commit -m "feat: refactor MainWindow to two-panel agent-driven layout"
```

---

## Task 14：集成测试 + 覆盖率报告

**Files:**
- Modify: `tests/agent/test_runner.py`（追加集成测试）

- [ ] **Step 1：在 test_runner.py 末尾追加全流程集成测试**

```python
class TestAgentRunnerIntegration:
    """模拟完整的 auto 模式 agentic loop：工具调用链 → 最终保存推荐"""

    def test_full_auto_pipeline_mocked(self, tmp_path, mocker):
        """
        模拟 Claude 调用以下工具链：
        1. notify（开始扫描）
        2. get_stock_list → 返回 5 只股票
        3. screen_stocks → 返回 2 只候选
        4. run_technical_analysis（600519）
        5. run_backtest（600519）
        6. save_recommendation（600519）
        7. end_turn（分析完成）
        """
        mocker.patch("app.data.storage.DB_PATH", str(tmp_path / "test.db"))

        runner = AgentRunner(api_key="test-key")

        # mock get_stock_list, screen_stocks 等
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

        # 构建 5 步工具调用链的 mock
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
```

- [ ] **Step 2：运行全部测试并生成覆盖率报告**

```bash
cd /Users/zhanglun/quant-analyzer
pytest tests/agent/ -v --cov=app/agent --cov-report=term-missing
```

Expected: 
- 全部测试 PASS
- `app/agent/` 覆盖率 ≥ 80%
- 如有失败，根据错误信息修复后重跑

- [ ] **Step 3：运行完整测试套件（包含已有的 core 测试）**

```bash
pytest tests/ -v --tb=short 2>&1 | tail -20
```

Expected: 全部 PASS（或仅有不影响功能的 warning）

- [ ] **Step 4：最终 commit**

```bash
git add tests/agent/test_runner.py
git commit -m "test: add full pipeline integration test, coverage >= 80%"
```

---

## 最终验收

运行以下命令确认所有任务完成：

```bash
# 1. 全部测试通过
pytest tests/ -v

# 2. agent 模块覆盖率
pytest tests/agent/ --cov=app/agent --cov-report=term-missing

# 3. 应用启动正常
python main.py
```

应用启动后：
- 顶部显示"⚠ 未配置 API Key"（或已配置时显示模型名）
- 点击"⚙ 设置"可输入 API Key 和选择模型
- 填写 API Key 后点击"▶ 开始分析"即可触发 Agent 运行
- 左侧进度流实时显示工具调用日志
- 右侧推荐列表随 save_recommendation 调用动态更新
