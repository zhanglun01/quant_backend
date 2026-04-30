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
