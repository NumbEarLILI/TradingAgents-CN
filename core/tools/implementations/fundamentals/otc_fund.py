"""场外开放式基金研究工具。

只查询净值和申购估算，不提交模拟或实盘委托。
下单走模拟交易接口 POST /api/paper/funds/subscribe。
"""

import logging
from typing import Annotated, Optional

from langchain_core.tools import tool

from core.tools.base import register_tool

logger = logging.getLogger(__name__)


@tool
@register_tool(
    tool_id="get_otc_fund_profile",
    name="场外基金研究",
    description="查询国内场外开放式基金（6位代码，如000001、008888）的资料、费率、净值业绩、回撤和持仓。只做研究，不会下单。",
    category="fundamentals",
    is_online=True,
    auto_register=True,
    capability_tags=["otc_fund", "mutual_fund", "fund_nav", "fund_purchase", "场外基金"],
    tool_role_hint="specialized",
    output_shape="markdown",
    preferred_for=["otc_fund_research", "fund_subscription_estimate"],
    data_source_handling="self_contained",
)
def get_otc_fund_profile(
    symbol: Annotated[str, "6位场外基金代码，例如 000001。不要传场内 ETF 代码"],
    amount: Annotated[Optional[float], "可选申购金额（元）。传入后只返回估算份额，不会下单"] = None,
) -> str:
    """查询场外基金资料和申购估算。"""
    from app.services.otc_fund.errors import OtcFundError
    from app.services.otc_fund.profile import render_otc_fund_profile

    try:
        return render_otc_fund_profile(symbol, amount)
    except OtcFundError as exc:
        logger.info("场外基金研究失败: %s", exc)
        return f"❌ {exc}"
    except Exception as exc:  # noqa: BLE001 - 工具边界要把异常收成文本
        logger.warning("场外基金研究异常: %s", exc)
        return f"❌ 场外基金研究失败: {exc}"
