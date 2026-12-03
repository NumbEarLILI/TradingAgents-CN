"""供路由和研究工具调用的场外基金入口。"""

from typing import Any, Dict, Optional

from app.services.otc_fund.calendar import shanghai_now
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.config import OtcFundConfig, load_otc_fund_config
from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.pricing import build_redemption_estimate, estimate_subscription
from app.services.otc_fund.profile import render_fund_analysis


class OtcFundService:
    def __init__(self, broker: Any, research: Any, config: OtcFundConfig, now_provider=None):
        self.broker = broker
        # 不能叫 research：实例属性会盖住下面的 research() 方法，HTTP 查询会变成调用行情对象。
        self.quote_provider = research
        self.config = config
        self.now_provider = now_provider or shanghai_now

    async def research(
        self,
        code: str,
        amount: Optional[float] = None,
        shares: Optional[float] = None,
    ) -> Dict[str, Any]:
        """查询研究和估算。不调用经纪适配器，因此不会申购或赎回。"""
        normalized = normalize_otc_fund_code(code)
        quote = self.quote_provider.get_quote(normalized)
        quote.code = normalized
        now = self.now_provider()
        estimate = None
        if amount is not None:
            estimate = estimate_subscription(
                quote,
                amount,
                now=now,
                fee_discount=self.config.fee_discount,
            )
        redeem_estimate = None
        if shares is not None:
            redeem_estimate = build_redemption_estimate(quote, shares, now=now)
        return {
            "quote": quote.to_dict(),
            "estimate": None if estimate is None else estimate.to_dict(),
            "redeem_estimate": None if redeem_estimate is None else redeem_estimate.to_dict(),
            "report": render_fund_analysis(quote, estimate, redeem_estimate),
            "execution": self.config.to_public_dict(),
            "order_placed": False,
        }

    async def subscribe(self, user_id: str, code: str, amount: float, **kwargs) -> Dict[str, Any]:
        order = await self.broker.subscribe(user_id, code, amount, **kwargs)
        order["order_placed"] = True
        order["execution"] = self.config.to_public_dict()
        return order

    async def redeem(self, user_id: str, code: str, shares: float, **kwargs) -> Dict[str, Any]:
        order = await self.broker.redeem(user_id, code, shares, **kwargs)
        order["order_placed"] = True
        order["execution"] = self.config.to_public_dict()
        return order

    async def list_positions(self, user_id: str):
        return await self.broker.list_positions(user_id)

    async def list_orders(self, user_id: str, limit: int = 50):
        return await self.broker.list_orders(user_id, limit=limit)

    async def get_order(self, user_id: str, order_id: str):
        return await self.broker.get_order(user_id, order_id)


def build_otc_fund_service(db: Any = None, *, config: Optional[OtcFundConfig] = None, now_provider=None, research=None, broker=None) -> OtcFundService:
    """按 OTC_FUND_BROKER 组装服务。测试可以传入 broker 或 research。"""
    resolved = config or load_otc_fund_config()
    if research is None:
        from app.services.otc_fund.akshare_client import AkshareResearchProvider
        research = AkshareResearchProvider()

    if broker is None:
        if resolved.broker == "qmt":
            from app.services.otc_fund.qmt_broker import QmtOtcFundBroker, XtQuantOtcFundClient
            broker = QmtOtcFundBroker(
                client=XtQuantOtcFundClient(resolved),
                research=research,
                config=resolved,
            )
        else:
            from app.services.otc_fund.ledger import MongoPaperFundLedger
            from app.services.otc_fund.paper_broker import PaperOtcFundBroker
            if db is None:
                raise OtcFundError("模拟场外基金申购需要模拟账户数据库")
            broker = PaperOtcFundBroker(
                ledger=MongoPaperFundLedger(db),
                research=research,
                fee_discount=resolved.fee_discount,
                now_provider=now_provider,
            )

    return OtcFundService(broker=broker, research=research, config=resolved, now_provider=now_provider)
