"""场外基金研究：资料、费率、净值业绩和持仓。查询仍然不会下单。"""

import json
import math
import statistics
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.fees import amount_ceiling, is_short_hold
from app.services.otc_fund.performance import compute_performance, downsample_nav
from app.services.otc_fund.pricing import estimate_subscription
from app.services.otc_fund.profile import render_fund_analysis
from app.services.otc_fund.akshare_client import candidate_report_dates, fetch_akshare_fund_payload
from app.services.otc_fund.research import PayloadResearchProvider, normalize_fund_payload
from app.services.otc_fund.service import OtcFundService
from app.services.otc_fund.config import OtcFundConfig

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "otc_fund" / "008888.json"
LEGACY = Path(__file__).resolve().parents[2] / "fixtures" / "otc_fund" / "000001.json"
SHANGHAI = ZoneInfo("Asia/Shanghai")
MOMENT = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)


def _payload():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _quote():
    return normalize_fund_payload("008888", _payload(), source="fixture")


def test_amount_ceiling_ignores_holding_period_and_reads_yuan():
    assert amount_ceiling("小于100万元") == 1_000_000
    assert amount_ceiling("大于等于100万元，小于500万元") == 5_000_000
    assert amount_ceiling("大于等于500万元") == float("inf")
    assert amount_ceiling("0.0万<买入金额<100.0万") == 1_000_000
    assert amount_ceiling("小于7天") is None
    assert amount_ceiling("---") is None
    assert is_short_hold("小于7天") is True
    assert is_short_hold("大于等于7天") is False
    assert is_short_hold("0.0天<持有期限<7.0天") is True
    assert is_short_hold("7.0天<=持有期限") is False


def test_c_class_fixture_uses_published_zero_purchase_fee_not_a_fallback():
    quote = _quote()
    assert quote.name == "华夏国证半导体芯片ETF联接C"
    assert quote.share_class == "C"
    assert quote.manager == "赵宗庭"
    assert quote.company == "华夏基金"
    assert quote.inception_date == "2020-06-02"
    assert "102.45亿元" in quote.aum
    assert quote.risk_level is None
    assert "国证半导体芯片指数" in quote.benchmark
    assert quote.tracking_target == "国证半导体芯片指数"
    assert quote.fee_rate == 0
    assert quote.fee_rate_origin == "published"
    assert quote.fee_tiers is None
    assert quote.management_fee_rate == pytest.approx(0.005)
    assert quote.custody_fee_rate == pytest.approx(0.001)
    assert quote.sales_service_fee_rate == pytest.approx(0.003)
    assert quote.redeem_fee_rate == 0
    assert quote.redeem_fee_basis == "持有满7天的公布费率"
    assert any(tier["short_hold"] and tier["rate"] == pytest.approx(0.015) for tier in quote.redeem_fee_tiers)
    assert "申购费率未公布" not in quote.fee_gaps
    assert quote.nav == pytest.approx(1.2)
    assert "不是实时行情" in " ".join(quote.warnings)
    assert quote.holdings[0]["name"] == "寒武纪"
    assert quote.holdings[0]["weight_pct"] == pytest.approx(0.23)
    assert all("2季度" not in item["period"] for item in quote.holdings)
    assert quote.asset_allocation[0]["asset"] == "股票"
    assert quote.peer["rows"][0] == {"period": "近1月", "rank": "111/4579"}
    assert all(row["period"] != "2024" for row in quote.peer["rows"])

    estimate = estimate_subscription(quote, 1000, now=MOMENT)
    assert estimate.fee == 0
    assert estimate.fee_rate == 0
    assert estimate.fee_rate_source == "quote"
    assert estimate.estimated_shares == 833.33
    assert not any("通用股票型" in item for item in estimate.warnings)


@pytest.mark.asyncio
async def test_c_class_analysis_lists_short_hold_penalty_and_does_not_order():
    provider = PayloadResearchProvider({"008888": _payload()})
    service = OtcFundService(
        broker=None,
        research=provider,
        config=OtcFundConfig(),
        now_provider=lambda: MOMENT,
    )

    result = await service.research("008888", amount=1000, shares=100)
    assert result["order_placed"] is False
    assert result["execution"]["broker"] == "paper"
    assert result["estimate"]["fee_rate_source"] == "quote"
    assert result["redeem_estimate"]["fee"] == 0
    assert result["redeem_estimate"]["net_amount"] == 120
    report = result["report"]
    assert "不会提交申购或赎回" in report
    assert "赵宗庭" in report
    assert "0.00%（公布费率）" in report
    assert "0.30%/年" in report
    assert "0.50%/年" in report
    assert "1.50%" in report
    assert "惩罚" in report
    assert "近1周" in report
    assert "+20.00%" in report
    assert "近6月" in report
    assert "-20.00%" in report
    assert "近3年" in report
    assert "+50.00%" in report
    assert "成立以来" in report
    assert "-33.33%" in report
    assert "累计净值" in report
    assert "寒武纪" in report
    assert "111/4579" in report
    assert "不是实时行情" in report
    assert "generic_fallback" not in report
    assert any("不满 7 天" in item for item in result["redeem_estimate"]["warnings"])


def test_missing_c_class_fee_is_not_assumed_zero_or_silent_fallback():
    payload = {
        "basic_rows": [
            {"item": "基金名称", "value": "示例联接C"},
            {"item": "基金类型", "value": "指数型-股票"},
            {"item": "申购状态", "value": "开放申购"},
        ],
        "nav_rows": [{"净值日期": "2026-12-02", "单位净值": 1.2}],
    }
    quote = normalize_fund_payload("008888", payload, source="fixture")
    assert quote.share_class == "C"
    assert quote.fee_rate is None
    assert quote.fee_rate_origin is None
    assert "申购费率未公布" in quote.fee_gaps
    assert quote.sales_service_fee_rate is None
    estimate = estimate_subscription(quote, 1000, now=MOMENT)
    assert estimate.fee_rate_source == "generic_fallback"
    assert estimate.fee_rate == pytest.approx(0.015)
    assert any("C 类" in item for item in estimate.warnings)
    assert any("不是 0 费率" in item for item in estimate.warnings)
    report = render_fund_analysis(quote, estimate)
    assert "未公布" in report
    assert "generic_fallback" in report


def test_max_redeem_fee_without_tiers_is_not_used_as_the_estimate_rate():
    payload = {
        "basic_rows": [
            {"item": "基金名称", "value": "示例混合"},
            {"item": "申购状态", "value": "开放申购"},
            {"item": "最高赎回费率", "value": "1.50%"},
        ],
        "nav_rows": [{"净值日期": "2026-12-02", "单位净值": 1.0}],
    }
    quote = normalize_fund_payload("000001", payload, source="fixture")
    assert quote.redeem_fee_rate is None
    assert quote.max_redeem_fee_rate == pytest.approx(0.015)
    assert quote.redeem_fee_tiers == []


def test_performance_windows_drawdown_and_daily_volatility():
    quote = _quote()
    performance = quote.performance
    by_label = {item["label"]: item for item in performance["periods"]}
    assert by_label["近1周"]["return"] == pytest.approx(0.2)
    assert by_label["近1月"]["return"] == pytest.approx(0.2)
    assert by_label["近3月"]["return"] == pytest.approx(0.2)
    assert by_label["近6月"]["return"] == pytest.approx(-0.2)
    assert by_label["近1年"]["return"] == pytest.approx(0.2)
    assert by_label["近3年"]["return"] == pytest.approx(0.5)
    assert by_label["今年来"]["return"] == pytest.approx(0.2)
    assert by_label["成立以来"]["available"] is True
    assert by_label["成立以来"]["return"] == pytest.approx(0.2)
    assert "series" not in {item["key"] for item in performance["periods"]}
    assert performance["max_drawdown"] == pytest.approx(-1 / 3)
    assert performance["max_drawdown_peak_date"] == "2026-06-02"
    assert performance["max_drawdown_trough_date"] == "2026-09-02"
    assert "252" in performance["volatility_method"]
    assert performance["risk_window"].startswith("2020-06-02")
    assert len(quote.nav_series) >= 2
    assert quote.nav_series[-1]["date"] == "2026-12-02"
    assert quote.nav_series[-1]["accumulated_nav"] == pytest.approx(1.2)

    navs = [1.0]
    changes = (0.01, -0.01, 0.01, -0.01, 0.01, -0.01)
    for change in changes:
        navs.append(navs[-1] * (1 + change))
    points = [(f"2026-11-{2 + index:02d}", nav) for index, nav in enumerate(navs)]
    result = compute_performance(points, inception_date=None, nav_basis="单位净值", nav_basis_note="测试")
    expected = statistics.stdev(changes) * math.sqrt(252)
    assert result["annualized_volatility"] == pytest.approx(expected)
    assert result["periods"][0]["label"] == "近1周"
    assert result["periods"][0]["available"] is False


def test_short_nav_history_marks_windows_unavailable_and_omits_peer():
    payload = json.loads(LEGACY.read_text(encoding="utf-8"))
    quote = normalize_fund_payload("000001", payload, source="fixture")
    assert quote.nav == pytest.approx(1.052)
    assert quote.fee_rate == pytest.approx(0.015)
    assert quote.peer is None
    by_label = {item["label"]: item for item in quote.performance["periods"]}
    assert by_label["近1周"]["available"] is False
    assert by_label["成立以来"]["available"] is False
    assert by_label["自序列起点"]["available"] is True
    report = render_fund_analysis(quote)
    assert "区间不足" in report
    assert "## 同类排名" not in report
    assert "没有读到公开重仓股" in report
    assert "没有读到公开资产配置" in report


def test_downsample_keeps_the_last_nav_point():
    points = [{"date": f"2020-01-{index:02d}", "nav": index} for index in range(1, 29)]
    points += [{"date": f"2021-{(index % 12) + 1:02d}-01", "nav": index} for index in range(30, 900)]
    sampled = downsample_nav(points, limit=480)
    assert len(sampled) == 480
    assert sampled[-1] == points[-1]


def test_partial_akshare_failure_keeps_nav_and_records_a_warning():
    class _Broken:
        def fund_individual_basic_info_xq(self, symbol):
            raise RuntimeError("basic down")

        def fund_overview_em(self, symbol):
            raise RuntimeError("overview down")

        def fund_open_fund_info_em(self, symbol, indicator):
            if indicator == "单位净值走势":
                return [{"净值日期": "2026-12-02", "单位净值": 1.25}]
            raise RuntimeError(f"{indicator} down")

        def fund_fee_em(self, symbol, indicator):
            raise RuntimeError("fee down")

        def fund_individual_detail_info_xq(self, symbol):
            raise RuntimeError("rules down")

        def fund_portfolio_hold_em(self, symbol, date):
            raise RuntimeError("holdings down")

        def fund_individual_achievement_xq(self, symbol):
            raise RuntimeError("rank down")

    from app.services.otc_fund.akshare_client import fetch_akshare_fund_payload

    payload = fetch_akshare_fund_payload("008888", ak=_Broken())
    quote = normalize_fund_payload("008888", payload, source="akshare")
    assert quote.nav == pytest.approx(1.25)
    assert quote.fee_rate is None
    assert quote.holdings == []
    assert quote.peer is None
    assert any("没有取到" in item for item in quote.warnings)
    report = render_fund_analysis(quote)
    assert "没有读到公开重仓股" in report
    assert "## 同类排名" not in report


def test_akshare_lists_fee_columns_from_the_public_error_and_keeps_zero_rates():
    class _Fees:
        def fund_individual_basic_info_xq(self, symbol):
            return [{"item": "基金名称", "value": "华夏国证半导体芯片ETF联接C"}]

        def fund_overview_em(self, symbol):
            return []

        def fund_open_fund_info_em(self, symbol, indicator):
            if indicator == "单位净值走势":
                return [{"净值日期": "2026-12-02", "单位净值": 1.0}]
            return []

        def fund_fee_em(self, symbol, indicator):
            if indicator == "__not_a_fee_column__":
                raise RuntimeError("基金 008888 的购买信息里没有栏目，可选的 indicator 有：运作费用、申购费率、赎回费率、认购费率")
            tables = {
                "运作费用": [{"费用类别": "销售服务费率", "费率": "0.30%（每年）"}],
                "申购费率": [{"适用金额": "---", "费率": "0.00%"}],
                "赎回费率": [
                    {"适用期限": "小于7天", "赎回费率": "1.50%"},
                    {"适用期限": "大于等于7天", "赎回费率": "0.00%"},
                ],
            }
            return tables[indicator]

        def fund_portfolio_hold_em(self, symbol, date):
            return []

        def fund_individual_achievement_xq(self, symbol):
            return []

    from app.services.otc_fund.akshare_client import fetch_akshare_fund_payload

    payload = fetch_akshare_fund_payload("008888", ak=_Fees())
    assert "认购费率" not in payload["fee_tables"]
    quote = normalize_fund_payload("008888", payload, source="akshare")
    assert quote.share_class == "C"
    assert quote.fee_rate == 0
    assert quote.sales_service_fee_rate == pytest.approx(0.003)
    assert quote.redeem_fee_rate == 0


def test_profile_text_purchase_floor_and_published_risk_are_kept():
    payload = {
        "basic_rows": [
            {"item": "基金名称", "value": "示例联接C"},
            {"item": "申购状态", "value": "开放申购"},
            {"item": "投资目标", "value": "跟踪标的指数"},
            {"item": "投资策略", "value": "主要投资目标ETF"},
            {"item": "基金评级", "value": "暂无评级"},
            {"item": "评级机构", "value": "晨星评级"},
            {"item": "份额规模", "value": "56.79亿份"},
            {"item": "成立来分红", "value": "每份累计0.00元（0次）"},
        ],
        "nav_rows": [{"净值日期": "2026-12-02", "单位净值": 1.2}],
        "fee_tables": {
            "申购与赎回金额": [
                {"项目": "申购起点", "金额": "10.00元"},
                {"项目": "定投起点", "金额": "10.00元"},
            ],
        },
        "analysis_rows": [
            {"周期": "近1年", "年化波动率": 28.5, "年化夏普比率": 0.42, "最大回撤": 33.2},
        ],
        "profit_rows": [
            {"持有时长": "满1年", "盈利概率": 61, "平均收益": 8.2},
        ],
        "dividend_rows": [
            {"年份": "2024年", "权益登记日": "2024-01-16", "每份分红": "每份派现金0.01元"},
        ],
        "bond_rows": [
            {"债券代码": "019547", "债券名称": "16国债19", "占净值比例": 1.2, "季度": "2026年3季度债券投资明细"},
        ],
        "peer_rows": [
            {"业绩类型": "阶段业绩", "周期": "近1年", "周期收益同类排名": "160/3747", "本产品区间收益": 11.03, "本产品最大回撤": 52.88},
        ],
    }
    quote = normalize_fund_payload("008888", payload, source="fixture")
    assert quote.investment_objective == "跟踪标的指数"
    assert quote.investment_strategy == "主要投资目标ETF"
    assert quote.rating == "暂无评级"
    assert quote.rating_agency == "晨星评级"
    assert quote.share_scale == "56.79亿份"
    assert quote.dividend_since_inception.startswith("每份累计")
    assert quote.min_purchase_amount == 10
    assert quote.published_risk[0]["volatility_pct"] == pytest.approx(28.5)
    assert quote.profit_probability[0]["holding_period"] == "满1年"
    assert quote.dividends[0]["per_share"] == "每份派现金0.01元"
    assert quote.bond_holdings[0]["name"] == "16国债19"
    assert quote.peer["rows"][0]["published_return_pct"] == pytest.approx(11.03)
    report = render_fund_analysis(quote)
    assert "投资目标: 跟踪标的指数" in report
    assert "公布的风险指标" in report
    assert "历史持有盈利概率" in report
    assert "16国债19" in report


def test_recent_quarter_dates_skip_the_unfinished_quarter():
    assert candidate_report_dates(datetime(2026, 12, 8).date())[:2] == ["20260930", "20260630"]


def test_allocation_is_fetched_even_when_stock_holdings_are_empty():
    class _Allocation:
        def __init__(self):
            self.allocation_dates = []

        def fund_individual_basic_info_xq(self, symbol):
            return [{"item": "基金名称", "value": "示例基金"}]

        def fund_overview_em(self, symbol):
            return []

        def fund_open_fund_info_em(self, symbol, indicator):
            if indicator == "单位净值走势":
                return [{"净值日期": "2026-12-02", "单位净值": 1.0}]
            return []

        def fund_fee_em(self, symbol, indicator):
            raise RuntimeError("没有费率栏目，可选的 indicator 有：无")

        def fund_portfolio_hold_em(self, symbol, date):
            return []

        def fund_individual_detail_hold_xq(self, symbol, date):
            self.allocation_dates.append(date)
            if date == "20260930":
                return [{"资产类型": "其他", "仓位占比": 93.12}]
            return []

        def fund_portfolio_industry_allocation_em(self, symbol, date):
            return []

        def fund_portfolio_bond_hold_em(self, symbol, date):
            return []

        def fund_individual_analysis_xq(self, symbol):
            return []

        def fund_individual_profit_probability_xq(self, symbol):
            return []

        def fund_individual_achievement_xq(self, symbol):
            return []

    client = _Allocation()
    payload = fetch_akshare_fund_payload("008888", ak=client)
    assert "20260930" in client.allocation_dates
    quote = normalize_fund_payload("008888", payload, source="akshare")
    assert quote.asset_allocation[0]["asset"] == "其他"
    assert quote.asset_allocation[0]["weight_pct"] == pytest.approx(93.12)
    assert quote.allocation_as_of == "2026-09-30"


def test_empty_akshare_result_still_fails_closed():
    class _Empty:
        def fund_individual_basic_info_xq(self, symbol):
            raise RuntimeError("down")

        def fund_overview_em(self, symbol):
            return []

        def fund_open_fund_info_em(self, symbol, indicator):
            return []

        def fund_fee_em(self, symbol, indicator):
            raise RuntimeError("down")

        def fund_individual_detail_info_xq(self, symbol):
            return []

        def fund_portfolio_hold_em(self, symbol, date):
            return []

        def fund_individual_achievement_xq(self, symbol):
            return []

    from app.services.otc_fund.akshare_client import fetch_akshare_fund_payload

    with pytest.raises(OtcFundError):
        fetch_akshare_fund_payload("008888", ak=_Empty())
