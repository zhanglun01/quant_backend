"""SQLite 本地数据存储"""
import sqlite3
import logging
from typing import Optional

import pandas as pd

from app.config import DB_PATH

logger = logging.getLogger(__name__)


def _get_conn() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


def init_db():
    """建表（幂等）"""
    conn = _get_conn()
    cur = conn.cursor()
    cur.executescript("""
        CREATE TABLE IF NOT EXISTS stock_list (
            code TEXT PRIMARY KEY,
            name TEXT,
            market TEXT DEFAULT '',
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS daily_data (
            code        TEXT,
            date        TEXT,
            open        REAL,
            high        REAL,
            low         REAL,
            close       REAL,
            volume      REAL,
            amount      REAL,
            pct_change  REAL,
            PRIMARY KEY (code, date)
        );

        CREATE INDEX IF NOT EXISTS idx_daily_code_date ON daily_data(code, date);

        CREATE TABLE IF NOT EXISTS paper_account (
            id          INTEGER PRIMARY KEY,
            balance     REAL,
            initial     REAL,
            updated_at  TEXT
        );

        CREATE TABLE IF NOT EXISTS paper_positions (
            code        TEXT PRIMARY KEY,
            shares      INTEGER,
            avg_price   REAL,
            cost        REAL,
            updated_at  TEXT
        );

        CREATE TABLE IF NOT EXISTS paper_orders (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            code          TEXT,
            direction     TEXT,
            shares        INTEGER,
            order_price   REAL,
            fill_price    REAL,
            commission    REAL,
            status        TEXT,
            strategy      TEXT,
            signal_reason TEXT,
            create_time   TEXT,
            fill_time     TEXT
        );

        CREATE TABLE IF NOT EXISTS real_orders (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            code           TEXT,
            direction      TEXT,
            shares         INTEGER,
            ref_price      REAL,
            est_amount     REAL,
            strategy       TEXT,
            signal_reason  TEXT,
            status         TEXT,
            create_time    TEXT,
            market         TEXT
        );

        CREATE TABLE IF NOT EXISTS recommendations (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            code           TEXT NOT NULL,
            name           TEXT,
            reason         TEXT,
            score          REAL,
            signal         TEXT DEFAULT '',
            backtest_return REAL DEFAULT 0.0,
            consensus      TEXT DEFAULT '',
            confidence     REAL DEFAULT 0.0,
            strategy_signals TEXT DEFAULT '',
            created_at     TEXT
        );
    """)
    # 旧版本 stock_list 无 market 列，兼容迁移
    try:
        cur.execute("ALTER TABLE stock_list ADD COLUMN market TEXT DEFAULT ''")
        conn.commit()
    except Exception:
        pass  # 列已存在，忽略
    # 旧版本 recommendations 无 consensus/confidence/strategy_signals 列，兼容迁移
    for col_def in [
        "ALTER TABLE recommendations ADD COLUMN consensus TEXT DEFAULT ''",
        "ALTER TABLE recommendations ADD COLUMN confidence REAL DEFAULT 0.0",
        "ALTER TABLE recommendations ADD COLUMN strategy_signals TEXT DEFAULT ''",
    ]:
        try:
            cur.execute(col_def)
            conn.commit()
        except Exception:
            pass  # 列已存在，忽略
    conn.commit()
    conn.close()


def save_stock_list(df: pd.DataFrame):
    """保存/更新股票列表"""
    conn = _get_conn()
    from datetime import datetime
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    rows = [
        (row["code"], row["name"], row.get("market", ""), now)
        for _, row in df.iterrows()
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO stock_list(code, name, market, updated_at) VALUES(?,?,?,?)",
        rows,
    )
    conn.commit()
    conn.close()


def load_stock_list() -> pd.DataFrame:
    """从本地加载股票列表"""
    conn = _get_conn()
    df = pd.read_sql("SELECT code, name, market FROM stock_list ORDER BY market, code", conn)
    conn.close()
    return df


def save_daily_data(df: pd.DataFrame):
    """保存日线数据（upsert）"""
    if df.empty:
        return
    conn = _get_conn()
    cols = ["code", "date", "open", "high", "low", "close", "volume", "amount", "pct_change"]
    tmp = df.copy()
    tmp["date"] = tmp["date"].astype(str).str[:10]
    for c in cols:
        if c not in tmp.columns:
            tmp[c] = None
    tmp = tmp[cols]
    tmp.to_sql("_tmp_daily", conn, if_exists="replace", index=False)
    conn.execute("""
        INSERT OR REPLACE INTO daily_data
        SELECT * FROM _tmp_daily
    """)
    conn.execute("DROP TABLE IF EXISTS _tmp_daily")
    conn.commit()
    conn.close()


def _to_dash_date(date_str: str) -> str:
    """将 YYYYMMDD 或 YYYY-MM-DD 统一转换为 YYYY-MM-DD"""
    s = date_str.strip()
    if len(s) == 8 and "-" not in s:
        return f"{s[:4]}-{s[4:6]}-{s[6:]}"
    return s[:10]


def load_daily_data(
    code: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> pd.DataFrame:
    """加载本地日线数据"""
    conn = _get_conn()
    sql = "SELECT * FROM daily_data WHERE code=?"
    params = [code]
    if start_date:
        sql += " AND date>=?"
        params.append(_to_dash_date(start_date))
    if end_date:
        sql += " AND date<=?"
        params.append(_to_dash_date(end_date))
    sql += " ORDER BY date"
    df = pd.read_sql(sql, conn, params=params)
    conn.close()
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
    return df


def get_data_range(code: str) -> tuple:
    """返回 (min_date, max_date) 字符串，若无数据返回 (None, None)"""
    conn = _get_conn()
    cur = conn.cursor()
    cur.execute("SELECT MIN(date), MAX(date) FROM daily_data WHERE code=?", (code,))
    row = cur.fetchone()
    conn.close()
    return row if row else (None, None)


def list_cached_stocks() -> list:
    """返回本地已有数据的股票代码列表"""
    conn = _get_conn()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT code FROM daily_data ORDER BY code")
    codes = [r[0] for r in cur.fetchall()]
    conn.close()
    return codes


# ─── 模拟交易存储函数 ─────────────────────────────────────────────────────────


def load_paper_account() -> dict:
    """加载模拟账户，若无记录返回 None"""
    conn = _get_conn()
    cur = conn.cursor()
    cur.execute("SELECT balance, initial, updated_at FROM paper_account WHERE id=1")
    row = cur.fetchone()
    conn.close()
    if row is None:
        return {}
    return {"balance": row[0], "initial": row[1], "updated_at": row[2]}


def save_paper_account(balance: float, initial: float):
    """保存/更新模拟账户（单条 upsert）"""
    from datetime import datetime
    conn = _get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO paper_account(id, balance, initial, updated_at) VALUES(1,?,?,?)",
        (balance, initial, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    conn.close()


def load_paper_positions() -> pd.DataFrame:
    """加载全部持仓，返回 DataFrame"""
    conn = _get_conn()
    df = pd.read_sql(
        "SELECT code, shares, avg_price, cost, updated_at FROM paper_positions",
        conn,
    )
    conn.close()
    return df


def save_paper_position(code: str, shares: int, avg_price: float, cost: float):
    """新增或更新一条持仓记录"""
    from datetime import datetime
    conn = _get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO paper_positions(code, shares, avg_price, cost, updated_at) VALUES(?,?,?,?,?)",
        (code, shares, avg_price, cost, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    conn.close()


def delete_paper_position(code: str):
    """删除持仓记录（清仓后调用）"""
    conn = _get_conn()
    conn.execute("DELETE FROM paper_positions WHERE code=?", (code,))
    conn.commit()
    conn.close()


def save_paper_order(order_dict: dict):
    """插入一条委托/成交记录"""
    conn = _get_conn()
    conn.execute(
        """INSERT INTO paper_orders
           (code, direction, shares, order_price, fill_price, commission,
            status, strategy, signal_reason, create_time, fill_time)
           VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            order_dict.get("code"),
            order_dict.get("direction"),
            order_dict.get("shares"),
            order_dict.get("order_price"),
            order_dict.get("fill_price"),
            order_dict.get("commission"),
            order_dict.get("status"),
            order_dict.get("strategy"),
            order_dict.get("signal_reason"),
            order_dict.get("create_time"),
            order_dict.get("fill_time"),
        ),
    )
    conn.commit()
    conn.close()


def load_paper_orders(limit: int = 100) -> pd.DataFrame:
    """加载最近委托记录（按时间倒序）"""
    conn = _get_conn()
    df = pd.read_sql(
        f"SELECT * FROM paper_orders ORDER BY id DESC LIMIT {int(limit)}",
        conn,
    )
    conn.close()
    return df


# ─── 真实交易存储函数 ──────────────────────────────────────────────────────────


def save_real_order(order_dict: dict):
    """插入一条真实交易委托记录"""
    conn = _get_conn()
    conn.execute(
        """INSERT INTO real_orders
           (code, direction, shares, ref_price, est_amount,
            strategy, signal_reason, status, create_time, market)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            order_dict.get("code"),
            order_dict.get("direction"),
            order_dict.get("shares"),
            order_dict.get("ref_price"),
            order_dict.get("est_amount"),
            order_dict.get("strategy"),
            order_dict.get("signal_reason"),
            order_dict.get("status"),
            order_dict.get("create_time"),
            order_dict.get("market"),
        ),
    )
    conn.commit()
    conn.close()


def load_real_orders(limit: int = 100) -> pd.DataFrame:
    """加载最近真实交易委托记录（按时间倒序）"""
    conn = _get_conn()
    df = pd.read_sql(
        f"SELECT * FROM real_orders ORDER BY id DESC LIMIT {int(limit)}",
        conn,
    )
    conn.close()
    return df


# ─── 推荐记录存储函数 ──────────────────────────────────────────────────────────


def save_recommendation(code: str, name: str, reason: str, score: float,
                         signal: str = "", backtest_return: float = 0.0,
                         consensus: str = "", confidence: float = 0.0,
                         strategy_signals=None) -> dict:
    import json
    from datetime import datetime
    signals_str = json.dumps(strategy_signals, ensure_ascii=False) if strategy_signals else ""
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO recommendations
               (code, name, reason, score, signal, backtest_return,
                consensus, confidence, strategy_signals, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (code, name, reason, score, signal, backtest_return,
         consensus, confidence, signals_str,
         datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
    )
    conn.commit()
    rec_id = cur.lastrowid
    conn.close()
    return {
        "id": rec_id,
        "code": code,
        "name": name,
        "reason": reason,
        "score": score,
        "signal": signal,
        "backtest_return": backtest_return,
        "consensus": consensus,
        "confidence": confidence,
        "strategy_signals": strategy_signals or {},
    }


def get_recommendations(limit: int = 20) -> list:
    import json
    conn = _get_conn()
    rows = conn.execute(
        """SELECT id, code, name, reason, score, signal, backtest_return,
                  consensus, confidence, strategy_signals, created_at
           FROM recommendations ORDER BY created_at DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()
    result = []
    for r in rows:
        signals_raw = r[9] or ""
        try:
            signals = json.loads(signals_raw) if signals_raw else {}
        except Exception:
            signals = {}
        result.append({
            "id": r[0], "code": r[1], "name": r[2], "reason": r[3],
            "score": r[4], "signal": r[5], "backtest_return": r[6],
            "consensus": r[7] or "", "confidence": r[8] or 0.0,
            "strategy_signals": signals, "created_at": r[10],
        })
    return result


# 初始化数据库
init_db()
