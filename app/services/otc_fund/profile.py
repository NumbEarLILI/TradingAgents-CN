"""把场外基金行情渲染成研究文本。不提交委托。"""

from typing import Optional

from app.services.otc_fund.calendar import shanghai_now
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.models import FundQuote, RedemptionEstimate, SubscriptionEstimate
from app.services.otc_fund.pricing import estimate_subscription


def render_fund_analysis(
    quote: FundQuote,
    estimate: Optional[SubscriptionEstimate] = None,
    redeem: Optional[RedemptionEstimate] = None,
) -> str:
    """把已经取到的行情和估算写成研究说明。不访问网络，也不下单。"""
    lines = [
        f"# {quote.code} 场外基金研究",
        "",
        "本工具只做研究，不会提交申购或赎回。",
        "",
        "## 基金资料",
        f"- 名称: {quote.name}",
        f"- 代码: {quote.code}",
        f"- 类型: {quote.fund_type or '-'}",
        f"- 单位净值: {quote.nav if quote.nav is not None else '-'}",
        f"- 净值日期: {quote.nav_date or '-'}",
        f"- 累计净值: {quote.accumulated_nav if quote.accumulated_nav is not None else '-'}",
        f"- 申购状态: {quote.purchase_status_raw or quote.purchase_status}",
        f"- 赎回状态: {quote.redeem_status}",
        f"- 起购金额: {quote.min_purchase_amount:.2f} 元",
        f"- 申购费率: {quote.fee_rate if quote.fee_rate is not None else '行情未提供'}",
        f"- 数据来源: {quote.source}",
        "",
    ]
    if estimate is not None:
        lines.extend([
            "## 按金额估算的申购",
            f"- 申购金额: {estimate.amount:.2f} 元",
            f"- 申购费: {estimate.fee:.2f} 元（费率 {estimate.fee_rate:.4%}，来源 {estimate.fee_rate_source}）",
            f"- 净申购金额: {estimate.net_amount:.2f} 元",
            f"- 估算份额: {estimate.estimated_shares:.2f}",
            f"- 申请日: {estimate.application_date}",
            f"- 预计确认日: {estimate.confirm_date}",
            f"- 净值是否为估算: {'是' if estimate.nav_is_estimate else '否'}",
        ])
        for warning in estimate.warnings:
            lines.append(f"- 注意: {warning}")
        lines.append("")
    if redeem is not None:
        lines.extend([
            "## 按份额估算的赎回",
            f"- 赎回份额: {redeem.shares:.2f}",
            f"- 估算赎回费: {redeem.fee:.2f} 元",
            f"- 估算赎回金额: {redeem.gross_amount:.2f} 元",
            f"- 估算到账: {redeem.net_amount:.2f} 元",
            f"- 申请日: {redeem.application_date}",
            f"- 预计确认日: {redeem.confirm_date}",
        ])
        for warning in redeem.warnings:
            lines.append(f"- 注意: {warning}")
        lines.append("")
    lines.append("场内 ETF 请使用 ETF 工具。申购或赎回模拟单请在模拟交易页面确认。")
    return "\n".join(lines)


def render_otc_fund_profile(
    symbol: str,
    amount: Optional[float] = None,
    provider=None,
    now=None,
    fee_discount: float = 1.0,
) -> str:
    """provider 默认走 AKShare。"""
    if provider is None:
        from app.services.otc_fund.akshare_client import AkshareResearchProvider
        provider = AkshareResearchProvider()

    code = normalize_otc_fund_code(symbol)
    quote = provider.get_quote(code)
    quote.code = code
    estimate = None
    if amount is not None:
        estimate = estimate_subscription(
            quote,
            amount,
            now=now or shanghai_now(),
            fee_discount=fee_discount,
        )
    return render_fund_analysis(quote, estimate)
