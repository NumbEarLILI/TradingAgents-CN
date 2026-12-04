"""按金额申购的份额与费用。

前端收费的内扣法（基金合同里常见的写法）：

    申购费用 = 申购金额 - 申购金额 / (1 + 申购费率)
    净申购金额 = 申购金额 - 申购费用
    申购份额 = 净申购金额 / 申请日单位净值，保留 2 位小数，第 3 位直接舍去

费用先四舍五入到分。行情没有给出费率时，使用文档中的通用股票型档位，
并在结果里标明 fee_rate_source=generic_fallback。
"""

import math
from datetime import datetime
from typing import List, Optional, Sequence, Tuple

from app.services.otc_fund.calendar import subscription_dates
from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.models import FundQuote, RedemptionEstimate, SubscriptionEstimate

# (金额上限, 费率)。最后一档用 inf。这是通用股票型前端申购费，不是某只基金的合同。
DEFAULT_FEE_TIERS: Tuple[Tuple[float, float], ...] = (
    (1_000_000, 0.015),
    (5_000_000, 0.010),
    (10_000_000, 0.006),
    (float("inf"), 0.001),
)


def truncate_to_cents(value: float) -> float:
    """保留 2 位小数，余数舍去。"""
    return math.floor((value * 100) + 1e-8) / 100


def _tier_rate(amount: float, tiers: Sequence[Tuple[float, float]]) -> float:
    for ceiling, rate in tiers:
        if amount < ceiling or ceiling == float("inf"):
            return rate
    return tiers[-1][1]


def select_fee_rate(quote: FundQuote, amount: float, fee_discount: float = 1.0) -> Tuple[float, str]:
    if fee_discount < 0 or fee_discount > 1:
        raise OtcFundError("OTC_FUND_FEE_DISCOUNT 必须在 0 到 1 之间")

    if quote.fee_tiers:
        tiers = tuple((float(item["max_amount"]), float(item["rate"])) for item in quote.fee_tiers)
        rate = _tier_rate(amount, tiers)
        source = "quote_tiers"
    elif quote.fee_rate is not None:
        rate = float(quote.fee_rate)
        source = "quote"
    else:
        rate = _tier_rate(amount, DEFAULT_FEE_TIERS)
        source = "generic_fallback"

    return rate * fee_discount, source


def estimate_subscription(
    quote: FundQuote,
    amount: float,
    *,
    now: datetime,
    fee_discount: float = 1.0,
) -> SubscriptionEstimate:
    amount = round(float(amount), 2)
    if amount <= 0:
        raise OtcFundError("申购金额必须大于 0")
    if quote.nav is None or quote.nav <= 0:
        raise OtcFundError(f"{quote.code} 缺少可用单位净值，不能估算申购份额")
    if amount + 1e-9 < float(quote.min_purchase_amount or 0):
        raise OtcFundError(
            f"申购金额 {amount:.2f} 低于起购金额 {quote.min_purchase_amount:.2f}"
        )
    if quote.purchase_status == "paused":
        raw = quote.purchase_status_raw or "暂停申购"
        raise OtcFundError(f"{quote.code} 当前不可申购（{raw}）")

    fee_rate, fee_source = select_fee_rate(quote, amount, fee_discount)
    if fee_rate < 0:
        raise OtcFundError("申购费率不能为负")

    net_unrounded = amount / (1 + fee_rate) if fee_rate else amount
    fee = round(amount - net_unrounded, 2)
    net_amount = round(amount - fee, 2)
    shares = truncate_to_cents(net_amount / quote.nav)
    if shares <= 0:
        raise OtcFundError("按当前净值和费率估算的申购份额为 0，请提高申购金额")

    application_date, confirm_date = subscription_dates(now)
    nav_is_estimate = not quote.nav_date or quote.nav_date != application_date
    warnings: List[str] = []
    if nav_is_estimate:
        warnings.append("份额按最近公布的单位净值估算。申请日净值通常收盘后才公布，确认份额可能不同。")
    if fee_source == "generic_fallback":
        warnings.append("行情没有给出申购费率，已使用通用股票型前端申购费档位，不是这只基金的合同费率，也不是 0 费率。")
        if quote.share_class == "C":
            warnings.append("这是 C 类份额。没有读到公布的申购费率，所以没有按 0 费率估算。")
    if quote.purchase_status == "unknown":
        warnings.append("行情没有给出申购状态。模拟申购仍会继续；实盘以券商柜台的受理结果为准。")
    if fee_discount not in (1, 1.0):
        warnings.append(f"已按 OTC_FUND_FEE_DISCOUNT={fee_discount} 对申购费率打折。")

    return SubscriptionEstimate(
        code=quote.code,
        amount=amount,
        nav=float(quote.nav),
        nav_date=quote.nav_date,
        nav_is_estimate=nav_is_estimate,
        fee_rate=fee_rate,
        fee_rate_source=fee_source,
        fee=fee,
        net_amount=net_amount,
        estimated_shares=shares,
        min_purchase_amount=float(quote.min_purchase_amount or 0),
        purchase_status=quote.purchase_status,
        application_date=application_date,
        confirm_date=confirm_date,
        warnings=warnings,
    )


def short_hold_redeem_rate(quote: FundQuote) -> Optional[float]:
    rates = [
        float(tier["rate"])
        for tier in (quote.redeem_fee_tiers or [])
        if tier.get("short_hold") and tier.get("rate") is not None
    ]
    if not rates:
        return None
    return max(rates)


def redemption_fee_warnings(quote: FundQuote) -> List[str]:
    """赎回估算说明。费率缺失时写明没有按 0 或惩罚费率扣款，有分档时写明持有假设。"""
    penalty = short_hold_redeem_rate(quote)
    warnings: List[str] = []
    if quote.redeem_fee_rate is None:
        if quote.redeem_fee_tiers:
            warnings.append("公布了分档赎回费，但估算不知道持有天数，因此没有扣除赎回费。请按持有期限查看费率表。")
        else:
            warnings.append("行情没有给出赎回费率，估算到账金额未扣除赎回费，也没有按持有不满 7 天加收惩罚性赎回费。")
        if penalty is not None:
            warnings.append(f"已公布的短期赎回费（持有不满 7 天）为 {penalty:.2%}，没有计入这笔估算。")
        if quote.max_redeem_fee_rate is not None and not quote.redeem_fee_tiers:
            warnings.append(
                f"档案标了最高赎回费率 {quote.max_redeem_fee_rate:.2%}，没有持有期限分档，估算没有按这个最高值扣费。"
            )
        return warnings
    if quote.redeem_fee_basis:
        warnings.append(f"赎回估算按{quote.redeem_fee_basis} {float(quote.redeem_fee_rate):.2%}。")
    if penalty is not None and float(quote.redeem_fee_rate) + 1e-12 < penalty:
        warnings.append(f"持有不满 7 天的惩罚性赎回费为 {penalty:.2%}，没有计入这笔估算。")
    return warnings


def build_redemption_estimate(quote: FundQuote, shares: float, *, now: datetime) -> RedemptionEstimate:
    """按最近净值估算赎回，不写账户、不提交委托。"""
    if quote.nav is None or quote.nav <= 0:
        raise OtcFundError(f"{quote.code} 缺少可用单位净值，不能估算赎回金额")
    if quote.redeem_status == "paused":
        raise OtcFundError(f"{quote.code} 当前不可赎回")

    shares = round(float(shares), 2)
    fee, net_amount, rate = estimate_redemption(shares, float(quote.nav), quote.redeem_fee_rate)
    gross_amount = round(net_amount + fee, 2)
    application_date, confirm_date = subscription_dates(now)
    fee_source = "quote" if quote.redeem_fee_rate is not None else "assumed_zero"
    warnings = redemption_fee_warnings(quote)
    if not quote.nav_date or quote.nav_date != application_date:
        warnings.append("赎回金额按最近公布的单位净值估算。确认净值通常在申请日收盘后才公布。")
    return RedemptionEstimate(
        code=quote.code,
        shares=shares,
        nav=float(quote.nav),
        nav_date=quote.nav_date,
        fee_rate=rate,
        fee_rate_source=fee_source,
        fee=fee,
        gross_amount=gross_amount,
        net_amount=net_amount,
        application_date=application_date,
        confirm_date=confirm_date,
        warnings=warnings,
    )


def estimate_redemption(shares: float, nav: float, redeem_fee_rate: Optional[float]) -> Tuple[float, float, float]:
    """返回 (赎回费, 到账金额, 实际使用的费率)。费率缺失时按 0。"""
    shares = round(float(shares), 2)
    if shares <= 0:
        raise OtcFundError("赎回份额必须大于 0")
    if nav <= 0:
        raise OtcFundError("缺少可用单位净值，不能估算赎回金额")
    rate = float(redeem_fee_rate or 0)
    if rate < 0:
        raise OtcFundError("赎回费率不能为负")
    gross = round(shares * nav, 2)
    fee = round(gross * rate, 2)
    net = round(gross - fee, 2)
    return fee, net, rate
