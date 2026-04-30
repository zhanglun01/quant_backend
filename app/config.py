"""应用全局配置"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_DIR = os.path.join(DATA_DIR, "db")

os.makedirs(DB_DIR, exist_ok=True)

DB_PATH = os.path.join(DB_DIR, "quant.db")

# 数据获取设置
DEFAULT_ADJUST = "qfq"          # 前复权
DEFAULT_START_DATE = "20200101"  # 默认回测起始日期

# 回测默认参数
DEFAULT_INITIAL_CAPITAL = 1_000_000.0  # 初始资金 100 万（足以覆盖高价股如贵州茅台）
DEFAULT_COMMISSION = 0.0003          # 佣金费率 0.03%
DEFAULT_SLIPPAGE = 0.001             # 滑点 0.1%
DEFAULT_STAMP_DUTY = 0.001           # 印花税 0.1%，卖出单边

# 图表配色（matplotlib）
CHART_STYLE = {
    "bg_color": "#1e1e2e",
    "text_color": "#cdd6f4",
    "up_color": "#f38ba8",
    "down_color": "#a6e3a1",
    "volume_color": "#89b4fa",
    "grid_color": "#313244",
    "ma_colors": ["#f9e2af", "#cba6f7", "#89dceb", "#fab387"],
}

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
