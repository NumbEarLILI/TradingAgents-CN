"""把场外基金行情渲染成研究文本。不提交委托。"""

from typing import Any, Dict, List, Optional

from app.services.otc_fund.calendar import shanghai_now
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.models import FundQuote, RedemptionEstimate, SubscriptionEstimate
from app.services.otc_fund.pricing import estimate_subscription


def _pct(rate: Optional[float], *, annual: bool = False, signed: bool = False) -> str:
    if rate is None:
        return "未公布"
    number = float(rate) * 100
    body = f"{abs(number):.2f}%"
    if number < 0:
        text = f"-{body}"
    elif signed and number > 0:
        text = f"+{body}"
    else:
        text = body
    return f"{text}/年" if annual else text


def _rating_text(quote) -> Optional[str]:
    if quote.rating and quote.rating_agency:
        return f"{quote.rating}（{quote.rating_agency}）"
    return quote.rating or quote.rating_agency


def _line(label: str, value: Any, missing: str = "未公布") -> str:
    if value is None or str(value).strip() in {"", "-", "--"}:
        return f"- {label}: {missing}"
    return f"- {label}: {value}"


def _fee_tier_lines(tiers: List[Dict[str, Any]]) -> List[str]:
    lines = []
    for tier in tiers:
        if tier.get("flat_text"):
            amount = tier["flat_text"]
        elif tier.get("rate") is not None:
            amount = _pct(tier.get("rate"))
        else:
            amount = tier.get("rate_text") or "未公布"
        penalty = "，持有不满 7 天的惩罚性费率" if tier.get("short_hold") else ""
        lines.append(f"  - {tier.get('condition') or '未注明条件'}: {amount}{penalty}")
    return lines


def _performance_lines(performance: Optional[Dict[str, Any]]) -> List[str]:
    if not performance:
        return ["- 区间收益: 没有净值序列"]
    lines = [
        f"- 计算基准: {performance.get('nav_basis') or '-'}",
        f"- 说明: {performance.get('nav_basis_note') or '-'}",
    ]
    for period in performance.get("periods") or []:
        if period.get("available") and period.get("return") is not None:
            window = ""
            if period.get("start_date") and period.get("end_date"):
                window = f"（{period['start_date']} → {period['end_date']}）"
            lines.append(f"- {period.get('label')}: {_pct(period.get('return'), signed=True)}{window}")
        else:
            lines.append(f"- {period.get('label')}: {period.get('reason') or '区间不足'}")
    window = performance.get("risk_window") or "样本不足"
    if performance.get("max_drawdown") is None:
        lines.append(f"- 最大回撤: 样本不足（窗口 {window}）")
    else:
        peak = performance.get("max_drawdown_peak_date") or "-"
        trough = performance.get("max_drawdown_trough_date") or "-"
        lines.append(
            f"- 最大回撤: {_pct(performance.get('max_drawdown'), signed=True)}"
            f"（窗口 {window}，高点 {peak}，低点 {trough}）"
        )
    if performance.get("annualized_volatility") is None:
        lines.append(f"- 年化波动: {performance.get('volatility_reason') or '样本不足'}")
    else:
        lines.append(
            f"- 年化波动: {_pct(performance.get('annualized_volatility'))}"
            f"（窗口 {window}，{performance.get('volatility_method')}）"
        )
    return lines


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
    ]
    for warning in quote.warnings:
        lines.append(f"- 注意: {warning}")
    if quote.warnings:
        lines.append("")
    lines.extend([
        "## 基金资料",
        f"- 名称: {quote.name}",
        *([f"- 全称: {quote.full_name}"] if quote.full_name else []),
        f"- 代码: {quote.code}",
        f"- 类型: {quote.fund_type or '-'}",
        _line("份额类别", f"{quote.share_class} 类" if quote.share_class else None, "未能从名称判断"),
        _line("基金经理", quote.manager),
        _line("基金公司", quote.company),
        _line("托管人", quote.custodian),
        _line("成立日期", quote.inception_date),
        _line("规模", quote.aum),
        _line("风险等级", quote.risk_level),
        _line("基金评级", _rating_text(quote), "未公布"),
        _line("份额规模", quote.share_scale),
        _line("成立来分红", quote.dividend_since_inception),
        _line("发行日期", quote.issue_date),
        _line("业绩比较基准", quote.benchmark),
        _line("跟踪标的", quote.tracking_target),
        f"- 单位净值: {quote.nav if quote.nav is not None else '-'}",
        f"- 净值日期: {quote.nav_date or '-'}",
        f"- 累计净值: {quote.accumulated_nav if quote.accumulated_nav is not None else '-'}",
        f"- 申购状态: {quote.purchase_status_raw or quote.purchase_status}",
        f"- 赎回状态: {quote.redeem_status}",
        f"- 起购金额: {quote.min_purchase_amount:.2f} 元",
        f"- 数据来源: {quote.source}",
        "",
    ])
    if quote.investment_objective or quote.investment_strategy or quote.risk_profile:
        lines.extend(["## 投资说明"])
        if quote.investment_objective:
            lines.append(f"- 投资目标: {quote.investment_objective}")
        if quote.investment_strategy:
            lines.append(f"- 投资策略: {quote.investment_strategy}")
        if quote.risk_profile:
            lines.append(f"- 风险收益特征: {quote.risk_profile}")
        lines.append("")
    lines.extend([
        "## 费率",
        "- 申购费率: "
        + (
            f"{_pct(quote.fee_rate)}（公布费率）"
            if quote.fee_rate is not None and quote.fee_rate_origin == "published"
            else (_pct(quote.fee_rate) if quote.fee_rate is not None else "未公布")
        ),
    ])
    if quote.fee_rate is None:
        lines.append("- 缺失的申购费率不会当成 0，也不会悄悄当成 1.5%。申购估算若仍给出费用，会单独标明 generic_fallback。")
    if quote.purchase_fee_tiers:
        lines.append("- 申购分档:")
        lines.extend(_fee_tier_lines(quote.purchase_fee_tiers))
    if quote.redeem_fee_tiers:
        lines.append("- 赎回分档:")
        lines.extend(_fee_tier_lines(quote.redeem_fee_tiers))
    elif quote.redeem_fee_rate is not None:
        lines.append(f"- 赎回费率: {_pct(quote.redeem_fee_rate)}")
    else:
        lines.append("- 赎回费率: 未公布")
    if quote.redeem_fee_basis:
        lines.append(f"- 赎回估算口径: {quote.redeem_fee_basis}")
    if quote.max_redeem_fee_rate is not None and not quote.redeem_fee_tiers:
        lines.append(f"- 档案中的最高赎回费率: {_pct(quote.max_redeem_fee_rate)}。没有持有期限分档，估算不按这个最高值扣费。")
    lines.append(f"- 管理费: {_pct(quote.management_fee_rate, annual=True)}")
    lines.append(f"- 托管费: {_pct(quote.custody_fee_rate, annual=True)}")
    lines.append(f"- 销售服务费: {_pct(quote.sales_service_fee_rate, annual=True)}")
    for gap in quote.fee_gaps:
        lines.append(f"- 缺失: {gap}")
    lines.extend(["", "## 业绩与风险"])
    lines.extend(_performance_lines(quote.performance))
    if quote.published_risk:
        lines.extend(["", "## 公布的风险指标", "- 来源: fund_individual_analysis_xq。这组数字不是上面按净值序列计算的结果。"])
        for item in quote.published_risk:
            lines.append(
                f"- {item.get('period')}: 年化波动 {item.get('volatility_pct') if item.get('volatility_pct') is not None else '-'}%"
                f"，夏普 {item.get('sharpe') if item.get('sharpe') is not None else '-'}"
                f"，最大回撤 {item.get('max_drawdown_pct') if item.get('max_drawdown_pct') is not None else '-'}%"
            )
    if quote.profit_probability:
        lines.extend(["", "## 历史持有盈利概率", "- 来源: fund_individual_profit_probability_xq。按历史任意时点买入后的统计，不是未来收益承诺。"])
        for item in quote.profit_probability:
            lines.append(
                f"- {item.get('holding_period')}: 盈利概率 {item.get('profit_probability_pct')}%"
                f"，平均收益 {item.get('average_return_pct')}%"
            )
    if quote.dividends:
        lines.extend(["", "## 分红"])
        for item in quote.dividends:
            lines.append(
                f"- {item.get('year') or item.get('register_date') or '-'}: {item.get('per_share') or '-'}"
            )
    lines.extend(["", "## 持仓与资产配置"])
    if quote.holdings:
        lines.append(f"- 重仓股报告期: {quote.holdings_as_of or '-'}")
        for item in quote.holdings:
            weight = "-" if item.get("weight_pct") is None else f"{item['weight_pct']:.2f}%"
            lines.append(f"  - {item.get('name') or '-'}（{item.get('code') or '-'}）占净值 {weight}")
    else:
        lines.append("- 没有读到公开重仓股。")
    if quote.asset_allocation:
        lines.append(f"- 资产配置{('（' + quote.allocation_as_of + '）') if quote.allocation_as_of else ''}:")
        for item in quote.asset_allocation:
            lines.append(f"  - {item.get('asset')}: {item.get('weight_pct'):.2f}%")
    else:
        lines.append("- 没有读到公开资产配置。")
    if quote.bond_holdings:
        lines.append("- 债券持仓:")
        for item in quote.bond_holdings:
            weight = "-" if item.get("weight_pct") is None else f"{item['weight_pct']:.2f}%"
            lines.append(f"  - {item.get('name') or '-'}（{item.get('code') or '-'}）占净值 {weight}")
    if quote.industry_allocation:
        lines.append("- 行业配置:")
        for item in quote.industry_allocation:
            lines.append(f"  - {item.get('name')}: {item.get('weight_pct'):.2f}%")
    if quote.peer and quote.peer.get("rows"):
        lines.extend([
            "",
            "## 同类排名",
            f"- 来源: {quote.peer.get('source') or '公开接口'}",
            "- 这里只列公开排名，不替代上面按净值序列计算的收益。",
        ])
        for row in quote.peer["rows"]:
            extra = ""
            if row.get("published_return_pct") is not None:
                extra += f"，公布收益 {row['published_return_pct']}%"
            if row.get("published_drawdown_pct") is not None:
                extra += f"，公布最大回撤 {row['published_drawdown_pct']}%"
            lines.append(f"- {row.get('period')}: {row.get('rank')}{extra}")
    lines.append("")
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
