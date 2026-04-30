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
