"""默认经纪适配器：把场外基金申购记入现有模拟账户。

现金在申请时扣除。份额先记为待确认，上海日期到达确认日后转为可用。
这是项目现有模拟交易的基金版本：同样写 paper_accounts / paper_orders，
但不按股票的整手股数成交。
"""

import logging
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from app.services.otc_fund.calendar import as_shanghai, shanghai_now, subscription_dates

logger = logging.getLogger(__name__)
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.errors import OtcFundError
from app.services.otc_fund.models import FundQuote
from app.services.otc_fund.pricing import estimate_redemption, estimate_subscription


def _shares(value: Any) -> float:
    return round(float(value or 0), 2)


def _blank_position(user_id: str, quote: FundQuote, now_iso: str) -> Dict[str, Any]:
    return {
        "user_id": user_id,
        "code": quote.code,
        "name": quote.name,
        "market": "OTC_FUND",
        "instrument_type": "otc_fund",
        "currency": "CNY",
        "quantity": 0.0,
        "available_qty": 0.0,
        "pending_qty": 0.0,
        "pending_redeem_qty": 0.0,
        "avg_cost": 0.0,
        "last_nav": quote.nav,
        "nav_date": quote.nav_date,
        "fund_type": quote.fund_type,
        "created_at": now_iso,
        "updated_at": now_iso,
    }


class PaperOtcFundBroker:
    """模拟申购。confirm_live 会被忽略，这个适配器不会连接券商。"""

    name = "paper"

    def __init__(
        self,
        ledger: Any,
        research: Any,
        *,
        fee_discount: float = 1.0,
        now_provider: Optional[Callable[[], datetime]] = None,
    ):
        self.ledger = ledger
        self.research = research
        self.fee_discount = fee_discount
        self.now_provider = now_provider or shanghai_now

    def _now(self) -> datetime:
        return self.now_provider()

    def _quote(self, code: str) -> FundQuote:
        normalized = normalize_otc_fund_code(code)
        quote = self.research.get_quote(normalized)
        if quote.code != normalized:
            quote.code = normalized
        return quote

    async def subscribe(
        self,
        user_id: str,
        code: str,
        amount: float,
        *,
        analysis_id: Optional[str] = None,
        confirm_live: bool = False,
    ) -> Dict[str, Any]:
        del confirm_live  # 模拟适配器不读取实盘确认开关
        quote = self._quote(code)
        now = self._now()
        estimate = estimate_subscription(quote, amount, now=now, fee_discount=self.fee_discount)
        await self.ledger.ensure_account(user_id)
        await self.settle_due(user_id, now=now)
        balances = await self.ledger.get_balances(user_id)
        if balances["cash"] + 1e-9 < estimate.amount:
            raise OtcFundError(
                f"可用CNY不足：需要 {estimate.amount:.2f}，可用 {balances['cash']:.2f}"
            )

        now_iso = now.isoformat()
        order = self._order_from_estimate(user_id, quote, estimate, analysis_id, now_iso)
        await self.ledger.add_cash(user_id, -estimate.amount)
        await self.ledger.insert_order(order)

        position = await self.ledger.get_position(user_id, quote.code) or _blank_position(user_id, quote, now_iso)
        old_shares = _shares(position.get("quantity"))
        new_shares = _shares(old_shares + estimate.estimated_shares)
        old_cost = float(position.get("avg_cost") or 0)
        total_cost = old_cost * old_shares + estimate.amount
        position.update({
            "name": quote.name,
            "fund_type": quote.fund_type,
            "quantity": new_shares,
            "pending_qty": _shares(_shares(position.get("pending_qty")) + estimate.estimated_shares),
            "avg_cost": round(total_cost / new_shares, 6) if new_shares else 0.0,
            "last_nav": quote.nav,
            "nav_date": quote.nav_date,
            "updated_at": now_iso,
        })
        await self.ledger.save_position(position)
        return order

    async def redeem(
        self,
        user_id: str,
        code: str,
        shares: float,
        *,
        confirm_live: bool = False,
    ) -> Dict[str, Any]:
        del confirm_live
        quote = self._quote(code)
        if quote.nav is None or quote.nav <= 0:
            raise OtcFundError(f"{quote.code} 缺少可用单位净值，不能估算赎回金额")
        if quote.redeem_status == "paused":
            raise OtcFundError(f"{quote.code} 当前不可赎回")

        shares = round(float(shares), 2)
        now = self._now()
        await self.settle_due(user_id, now=now)
        position = await self.ledger.get_position(user_id, quote.code)
        available = _shares(position.get("available_qty") if position else 0)
        if position is None or available + 1e-9 < shares:
            raise OtcFundError(f"可赎回份额不足：需要 {shares:.2f}，可用 {available:.2f}")

        fee, net_amount, rate = estimate_redemption(shares, float(quote.nav), quote.redeem_fee_rate)
        application_date, confirm_date = subscription_dates(now)
        now_iso = now.isoformat()
        order = {
            "order_id": uuid.uuid4().hex,
            "user_id": user_id,
            "code": quote.code,
            "name": quote.name,
            "market": "OTC_FUND",
            "instrument_type": "otc_fund",
            "currency": "CNY",
            "side": "redeem",
            "quantity": shares,
            "price": float(quote.nav),
            "amount": net_amount,
            "commission": fee,
            "status": "pending_confirm",
            "nav": float(quote.nav),
            "nav_date": quote.nav_date,
            "fee_rate": rate,
            "fee_rate_source": "quote" if quote.redeem_fee_rate is not None else "assumed_zero",
            "net_amount": net_amount,
            "estimated_shares": shares,
            "application_date": application_date,
            "confirm_date": confirm_date,
            "broker": self.name,
            "live": False,
            "created_at": now_iso,
            "filled_at": None,
            "warnings": [] if quote.redeem_fee_rate is not None else [
                "行情没有给出赎回费率，模拟到账金额未扣除赎回费，也没有按持有不满 7 天加收惩罚性赎回费。"
            ],
        }
        await self.ledger.insert_order(order)
        position["available_qty"] = _shares(available - shares)
        position["pending_redeem_qty"] = _shares(_shares(position.get("pending_redeem_qty")) + shares)
        position["last_nav"] = quote.nav
        position["nav_date"] = quote.nav_date
        position["updated_at"] = now_iso
        await self.ledger.save_position(position)
        return order

    async def list_positions(self, user_id: str) -> List[Dict[str, Any]]:
        await self.settle_due(user_id)
        positions = await self.ledger.list_positions(user_id)
        enriched = []
        for position in positions:
            try:
                quote = self._quote(position["code"])
                if quote.nav:
                    position["last_nav"] = quote.nav
                    position["nav_date"] = quote.nav_date
                    position["name"] = quote.name or position.get("name")
                    await self.ledger.save_position(position)
            except Exception:
                logger.debug("刷新场外基金净值失败 code=%s", position.get("code"), exc_info=True)
            nav = float(position.get("last_nav") or 0)
            quantity = _shares(position.get("quantity"))
            item = dict(position)
            item.pop("_id", None)
            item["market_value"] = round(nav * quantity, 2) if nav > 0 else None
            enriched.append(item)
        return enriched

    async def list_orders(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        await self.settle_due(user_id)
        orders = await self.ledger.list_orders(user_id, limit=limit)
        return [_public_order(item) for item in orders]

    async def get_order(self, user_id: str, order_id: str) -> Dict[str, Any]:
        await self.settle_due(user_id)
        order = await self.ledger.get_order(user_id, order_id)
        if not order:
            raise OtcFundError(f"订单不存在: {order_id}")
        return _public_order(order)

    async def settle_due(self, user_id: str, now: Optional[datetime] = None) -> int:
        moment = now or self._now()
        today = as_shanghai(moment).date().isoformat()
        pending = await self.ledger.list_orders(user_id, limit=None, status="pending_confirm")
        pending.sort(key=lambda item: item.get("created_at") or "")
        settled = 0
        for order in pending:
            if str(order.get("confirm_date") or "") > today:
                continue
            current = await self.ledger.get_order(user_id, order["order_id"])
            if not current or current.get("status") != "pending_confirm":
                continue
            order = current
            if order.get("side") == "subscribe":
                await self._confirm_subscribe(order, moment)
            elif order.get("side") == "redeem":
                await self._confirm_redeem(order, moment)
            else:
                continue
            settled += 1
        return settled

    async def _confirm_subscribe(self, order: Dict[str, Any], now: datetime) -> None:
        position = await self.ledger.get_position(order["user_id"], order["code"])
        if position:
            shares = _shares(order.get("estimated_shares"))
            position["pending_qty"] = _shares(_shares(position.get("pending_qty")) - shares)
            position["available_qty"] = _shares(_shares(position.get("available_qty")) + shares)
            position["updated_at"] = now.isoformat()
            await self.ledger.save_position(position)
        await self._mark_confirmed(order, now)

    async def _confirm_redeem(self, order: Dict[str, Any], now: datetime) -> None:
        position = await self.ledger.get_position(order["user_id"], order["code"])
        shares = _shares(order.get("estimated_shares"))
        proceeds = round(float(order.get("net_amount") or 0), 2)
        avg_cost = float(position.get("avg_cost") or 0) if position else 0.0
        pnl = round(proceeds - avg_cost * shares, 2)
        if position:
            position["quantity"] = _shares(_shares(position.get("quantity")) - shares)
            position["pending_redeem_qty"] = _shares(_shares(position.get("pending_redeem_qty")) - shares)
            position["updated_at"] = now.isoformat()
            if position["quantity"] <= 0 and _shares(position.get("pending_qty")) <= 0:
                await self.ledger.delete_position(order["user_id"], order["code"])
            else:
                await self.ledger.save_position(position)
        await self.ledger.add_cash(order["user_id"], proceeds, realized_delta=pnl)
        await self._mark_confirmed(order, now, pnl=pnl)

    async def _mark_confirmed(self, order: Dict[str, Any], now: datetime, pnl: float = 0.0) -> None:
        filled_at = now.isoformat()
        await self.ledger.update_order(order["user_id"], order["order_id"], {
            "status": "confirmed",
            "filled_at": filled_at,
        })
        await self.ledger.insert_trade({
            "user_id": order["user_id"],
            "order_id": order["order_id"],
            "code": order["code"],
            "name": order.get("name"),
            "market": "OTC_FUND",
            "instrument_type": "otc_fund",
            "currency": "CNY",
            "side": order["side"],
            "quantity": order.get("estimated_shares"),
            "price": order.get("nav") or order.get("price"),
            "amount": order.get("amount"),
            "commission": order.get("commission"),
            "pnl": pnl,
            "timestamp": filled_at,
            "broker": self.name,
        })

    def _order_from_estimate(self, user_id, quote, estimate, analysis_id, now_iso) -> Dict[str, Any]:
        order = {
            "order_id": uuid.uuid4().hex,
            "user_id": user_id,
            "code": quote.code,
            "name": quote.name,
            "market": "OTC_FUND",
            "instrument_type": "otc_fund",
            "currency": "CNY",
            "side": "subscribe",
            "quantity": estimate.estimated_shares,
            "price": estimate.nav,
            "amount": estimate.amount,
            "commission": estimate.fee,
            "status": "pending_confirm",
            "nav": estimate.nav,
            "nav_date": estimate.nav_date,
            "nav_is_estimate": estimate.nav_is_estimate,
            "fee_rate": estimate.fee_rate,
            "fee_rate_source": estimate.fee_rate_source,
            "net_amount": estimate.net_amount,
            "estimated_shares": estimate.estimated_shares,
            "min_purchase_amount": estimate.min_purchase_amount,
            "purchase_status": estimate.purchase_status,
            "application_date": estimate.application_date,
            "confirm_date": estimate.confirm_date,
            "broker": self.name,
            "live": False,
            "warnings": list(estimate.warnings),
            "created_at": now_iso,
            "filled_at": None,
        }
        if analysis_id:
            order["analysis_id"] = analysis_id
        return order


def _public_order(order: Dict[str, Any]) -> Dict[str, Any]:
    public = dict(order)
    public.pop("_id", None)
    return public
