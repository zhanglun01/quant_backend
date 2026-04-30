# quant-analyzer Agent 重构设计文档

**日期**：2026-04-30  
**状态**：待实现

---

## 背景

现有 `quant-analyzer` 是一个 PySide6 桌面量化分析工具，完全基于规则驱动（MA/MACD/RSI 等传统技术指标），没有 LLM 或 Agent 成分。本次重构目标：以 Claude API Tool Use 为核心，将现有功能重构为 Agent 驱动的智能选股分析系统。

---

## 一、整体架构

```
quant-analyzer/
├── app/
│   ├── agent/                    # 新增：Agent 核心层
│   │   ├── __init__.py
│   │   ├── runner.py             # Agent 主循环，管理 Claude API 调用
│   │   ├── tools.py              # 所有 Tool 定义（schema + 实现）
│   │   ├── modes/
│   │   │   ├── auto_mode.py      # 模式 A：全自动选股
│   │   │   ├── pool_mode.py      # 模式 B：股票池分析
│   │   │   └── chat_mode.py      # 模式 C：自然语言对话
│   │   └── prompts.py            # 各模式的 system prompt
│   ├── core/                     # 保留，内部逻辑不变
│   │   ├── strategy.py
│   │   ├── backtest.py
│   │   ├── predictor.py
│   │   └── indicators.py
│   ├── data/                     # 保留
│   ├── ui/
│   │   ├── main_window.py        # 重构：两栏布局
│   │   ├── panels/
│   │   │   ├── agent_panel.py    # 新增：左侧对话/输入面板
│   │   │   ├── result_panel.py   # 新增：右侧结果展示面板
│   │   │   └── settings_dialog.py # 新增：API Key + 模型配置
│   │   └── widgets/              # 复用旧 chart/table widget
│   └── config.py                 # 新增 ANTHROPIC_API_KEY, MODEL_NAME 配置项
└── tests/
    ├── agent/
    │   ├── test_tools.py
    │   ├── test_runner.py
    │   ├── test_screener.py
    │   └── fixtures/
    │       ├── mock_stock_list.csv
    │       └── mock_daily_data/
    ├── core/                     # 保留已有测试
    └── conftest.py
```

**核心分层原则：**
- `app/core/` 纯计算逻辑，不知道 Agent 存在
- `app/agent/tools.py` 是适配层，把 core 函数包成 Claude Tool
- `app/agent/runner.py` 是唯一与 Claude API 通信的地方
- UI 层只负责输入/展示，不直接调用 core

---

## 二、Agent Tools 定义

共 9 个工具：

| Tool | 入参 | 作用 |
|------|------|------|
| `fetch_data` | symbol, start_date, end_date | 抓取股票日线数据 |
| `get_stock_list` | market (A/HK/all) | 获取全量股票列表 |
| `run_technical_analysis` | symbol, df | 技术评分 + 信号 |
| `run_backtest` | symbol, strategy_type, params, df | 回测结果 |
| `screen_stocks` | symbols[], criteria | 批量筛选排名 |
| `run_strategy_signals` | symbol, strategy_type, params, df | 当前买卖信号 |
| `save_recommendation` | code, name, reason, score | 存库 |
| `notify` | message, level | UI 通知 |
| `get_saved_results` | limit | 读取历史推荐 |

**工具原则：**
- 每个工具是纯函数，无副作用（除 `save_recommendation`）
- `screen_stocks` 内部并发处理，对 Agent 暴露为单次调用
- 所有工具返回统一结构：`{"ok": bool, "data": ..., "error": str}`

---

## 三、三种运行模式

### 模式 A — 全自动（默认）

1. 调用 `get_stock_list` 获取 A 股（港股可选）
2. 基本面初筛（市值/换手率/PE 等），缩减到 200~500 只
3. 批量 `fetch_data` + `run_technical_analysis`，按评分排序
4. 对 Top 20 调用 `run_backtest`：跑全部 7 种内置策略，取夏普比率最高者作为代表结果
5. `save_recommendation` + `notify` 推送结果到 UI

可配置：扫描频率（手动/每日/每周）、市场范围、最大扫描数量

### 模式 B — 股票池

1. 用户输入自选股列表（代码或名称，逗号分隔）
2. 批量取数据，运行完整分析（技术分析 + 多策略回测）
3. 对比排名，给出"最值得关注的 3 只"及理由
4. 支持追问（多轮对话）

### 模式 C — 自然语言对话

- 用户输入自然语言查询，Agent 自主拆解任务、选择工具、执行后以自然语言回答
- 右侧同步展示图表和数据
- 支持多轮对话，保留 conversation history

**模式切换**：顶部三个 Tab，每种模式维护各自独立的对话历史，切换时互不影响。

---

## 四、筛选条件体系

### 基本面筛选（来源：akshare `stock_zh_a_spot_em`）

| 条件 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| 总市值 | 范围（亿元） | 20 ~ 2000 | 排除壳股和超大盘 |
| 流通市值 | 范围（亿元） | 10 ~ 1000 | — |
| 市盈率 PE | 范围 | 0 ~ 100 | 0=不限；负值自动排除 |
| 市净率 PB | 范围 | 0 ~ 20 | — |
| 换手率 | 范围（%） | 1 ~ 20 | 过低=流动性差，过高=炒作 |
| 量比 | 最小值 | 0.5 | 当日成交量 / 近5日均量 |
| 涨跌幅（今日） | 范围（%） | -9.9 ~ 9.9 | 排除涨跌停 |

### 技术指标筛选（来源：indicators.py）

| 条件 | 类型 | 默认值 |
|------|------|--------|
| RSI(14) | 范围 | 20 ~ 70 |
| MACD 状态 | 多选 | 不限（金叉/死叉/零轴上/零轴下）|
| 均线排列 | 多选 | 不限（多头/空头/均线收敛）|
| 布林带位置 | 多选 | 不限（上轨/中轨/下轨附近）|
| 近5日涨幅 | 范围（%） | -15 ~ 10 |
| 价格在MA20上方 | 开关 | 关 |
| 缩量回调 | 开关 | 关（近3日量持续低于MA20量）|

### 排除条件

| 条件 | 默认 |
|------|------|
| 排除 ST/\*ST | 开 |
| 排除科创板（688xxx） | 关 |
| 排除北交所（8xxxxx） | 开 |
| 排除新股（上市 < 180天） | 开 |
| 排除涨跌停股 | 开 |

### 综合评分权重

| 维度 | 权重 |
|------|------|
| 技术评分（predictor） | 40% |
| 回测夏普比率 | 30% |
| 换手率适中度 | 15% |
| 近5日涨跌幅 | 15% |

---

## 五、UI 布局

```
┌─────────────────────────────────────────────────────────────┐
│  [⚡ 全自动]  [📋 股票池]  [💬 对话]          ⚙ 设置       │
├──────────────────────┬──────────────────────────────────────┤
│ ▼ 筛选条件（折叠）   │                                      │
│   市值: 20~2000亿    │  [推荐列表 Tab] [图表 Tab] [详情 Tab]│
│   换手率: 1~20%  ... │                                      │
│──────────────────────│  # 代码   名称    评分  信号  回测   │
│                      │  1 600519 贵州茅台 82  买入  +23%   │
│  对话/输入区         │  2 ...                               │
│  (Agent 思考流)      │                                      │
│                      │  [查看详情] [加入股票池] [回测]      │
│  [   开始分析  ▶  ]  │                                      │
└──────────────────────┴──────────────────────────────────────┘
│  状态栏：Agent 正在分析第 47/200 只... 已找到 3 个候选      │
└─────────────────────────────────────────────────────────────┘
```

左侧固定 350px，右侧自适应。Agent 思考过程实时滚动显示（每次工具调用一行文字）。

---

## 六、数据流

```
用户操作
   │
   ▼
AgentPanel（UI 线程）
   │ 发送 task 到 AgentWorker（QThread）
   ▼
AgentRunner.run(task, mode, criteria)
   │  Claude API（stream）
   │  ◄──── tool_use block ────►  tools.py → core/data
   │  ◄──── text block       ────►  累积文本
   │
   ▼ emit signals（线程安全）
   ├── progress_signal  → 左侧状态流
   ├── result_signal    → 右侧推荐列表
   └── done_signal      → 状态栏 + 解锁按钮
```

Agent 在 `QThread` 中运行，UI 不阻塞。使用 Claude stream 模式实现实时进度展示。

---

## 七、错误处理

| 场景 | 处理方式 |
|------|---------|
| akshare 网络超时 | tool 返回 `{"ok": false}`，Agent 决定跳过或重试 |
| Claude API 限流 | 指数退避重试最多 3 次，失败后 emit error_signal |
| API Key 未配置 | 启动时检测，弹出设置对话框 |
| 扫描中断 | 已完成结果保留 DB，UI 显示"上次中断于第 N 只" |
| Tool 返回空数据 | Agent 跳过并在报告中注明 |

---

## 八、配置

存储路径：`~/.quant-analyzer/config.json`（加入 `.gitignore`）

```json
{
  "backend": "claude",
  "api_key": "",
  "model": "claude-sonnet-4-6",
  "auto_scan": {
    "market": ["A"],
    "max_stocks": 500,
    "schedule": "manual"
  }
}
```

---

## 九、自动化测试策略

```
tests/
├── agent/
│   ├── test_tools.py          # 每个 tool 单元测试（mock akshare）
│   ├── test_runner.py         # AgentRunner 端到端（mock Claude API）
│   ├── test_screener.py       # 筛选逻辑集成测试（fixture 数据）
│   └── fixtures/
│       ├── mock_stock_list.csv
│       └── mock_daily_data/   # 10只股票预置日线数据
├── core/                      # 已有，保留
└── conftest.py
```

- 目标覆盖率：`app/agent/` ≥ 80%
- CI 命令：`pytest tests/ --cov=app/agent --cov-report=term-missing`
- 开发过程中：每实现一个 tool，同步写对应测试；runner 实现后跑集成测试闭环修复

---

## 十、新增依赖

```
anthropic>=0.40.0      # Claude API SDK
pytest>=8.0.0
pytest-cov>=5.0.0
pytest-mock>=3.14.0
```
