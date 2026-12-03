"""迅投 QMT 场外基金通道。

项目里的 QMT 适配器只读行情和持仓，xtquant.order_stock 的文档委托类型也只有股票、
信用、期货和场内 ETF 申赎。迅投内置 passorder 另有一组操作号：

    OPT_OTC_FUND_PURCHASE = 201  场外基金申购
    OPT_OTC_FUND_REDEMPTION = 202 场外基金赎回

本适配器只在 xtconstant 确实暴露 OPT_OTC_FUND_PURCHASE=201 时提交申购，
委托数量使用申购金额的整数元，代码使用 `.OF` 后缀。缺少该常量时直接拒绝，
不会改用 STOCK_BUY。

实盘还要同时满足环境开关、确认口令，以及本次请求的 confirm_live=true。
QMT 沿用已登录的 MiniQMT 终端，不读取、不保存资金账号密码。
"""

import logging
from typing import Any, Dict, List, Optional

from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.errors import LiveTradingDisabled, OtcFundError
from app.services.otc_fund.pricing import estimate_subscription

logger = logging.getLogger(__name__)

OPT_OTC_FUND_PURCHASE = 201
OPT_OTC_FUND_REDEMPTION = 202
LIVE_CONFIRM_PHRASE = "I_UNDERSTAND_REAL_MONEY"
ORDER_STRATEGY = "otc_fund"


def qmt_otc_symbol(code: str, suffix: str = ".OF") -> str:
    normalized = normalize_otc_fund_code(code)
    text = suffix or ".OF"
    if not text.startswith("."):
        text = f".{text}"
    return f"{normalized}{text}"


def build_qmt_order_args(xtconstant: Any, side: str, code: str, volume: int, suffix: str = ".OF") -> Dict[str, Any]:
    """组装 order_stock 参数。委托类型只来自场外基金操作号。"""
    return {
        "stock_code": qmt_otc_symbol(code, suffix),
        "order_type": require_otc_order_type(xtconstant, side),
        "order_volume": int(volume),
        "price_type": getattr(xtconstant, "LATEST_PRICE", 5),
        "price": 0,
        "strategy_name": ORDER_STRATEGY,
        "order_remark": "otc_fund_purchase" if side == "subscribe" else "otc_fund_redeem",
    }


def require_otc_order_type(xtconstant: Any, side: str) -> int:
    """只有库里明确写出官方操作号时才返回它。"""
    if side == "subscribe":
        name = "OPT_OTC_FUND_PURCHASE"
        expected = OPT_OTC_FUND_PURCHASE
    elif side == "redeem":
        name = "OPT_OTC_FUND_REDEMPTION"
        expected = OPT_OTC_FUND_REDEMPTION
    else:
        raise OtcFundError(f"不支持的场外基金委托方向: {side}")

    value = getattr(xtconstant, name, None)
    if value != expected:
        raise OtcFundError(
            f"当前 xtquant 没有 {name}={expected}。"
            "MiniQMT 的 order_stock 文档只覆盖股票和场内 ETF，"
            "场外基金操作号来自迅投内置 passorder。"
            "本适配器不会改用股票买入。"
        )
    return int(value)


class QmtOtcFundBroker:
    """实盘适配器。行情估算仍来自研究数据源，成交份额以柜台回报为准。"""

    name = "qmt"

    def __init__(self, client: Any, research: Any, config: Any):
        self.client = client
        self.research = research
        self.config = config

    def _assert_live(self, confirm_live: bool) -> None:
        if self.config.broker != "qmt":
            raise LiveTradingDisabled("OTC_FUND_BROKER 不是 qmt")
        if not self.config.live_trading:
            raise LiveTradingDisabled(
                "实盘申购未开启。要向 QMT 提交场外基金申购，请设置 OTC_FUND_LIVE_TRADING=true"
            )
        if self.config.live_confirm != LIVE_CONFIRM_PHRASE:
            raise LiveTradingDisabled(
                "实盘确认口令不匹配。请设置 "
                f"OTC_FUND_LIVE_CONFIRM={LIVE_CONFIRM_PHRASE}，并在请求里传 confirm_live=true"
            )
        if not confirm_live:
            raise LiveTradingDisabled("这次请求没有带 confirm_live=true，已拒绝实盘委托")

    def _quote(self, code: str):
        normalized = normalize_otc_fund_code(code)
        quote = self.research.get_quote(normalized)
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
        del user_id
        self._assert_live(confirm_live)
        amount = round(float(amount), 2)
        if abs(amount - round(amount)) > 1e-8:
            raise OtcFundError("QMT 场外基金申购金额需要是整数元，柜台委托数量不接受角分")
        quote = self._quote(code)
        if quote.purchase_status == "paused":
            raw = quote.purchase_status_raw or "暂停申购"
            raise OtcFundError(f"{quote.code} 当前不可申购（{raw}）")
        if amount + 1e-9 < float(quote.min_purchase_amount or 0):
            raise OtcFundError(
                f"申购金额 {amount:.2f} 低于起购金额 {quote.min_purchase_amount:.2f}"
            )

        from app.services.otc_fund.calendar import shanghai_now

        estimate = None
        warnings = [
            "实盘委托已发往 QMT。估算份额只供对照，确认份额、费率和确认日以柜台回报为准。"
        ]
        try:
            estimate = estimate_subscription(
                quote,
                amount,
                now=shanghai_now(),
                fee_discount=getattr(self.config, "fee_discount", 1.0),
            )
            warnings.extend(estimate.warnings)
        except OtcFundError as exc:
            # 净值缺失时仍允许已通过三重确认的实盘委托，份额以柜台为准。
            warnings.append(str(exc))

        order_id = self.client.purchase(quote.code, int(round(amount)))
        if not isinstance(order_id, int) or order_id <= 0:
            raise OtcFundError(f"QMT 拒绝了场外基金申购，返回 {order_id}")

        logger.info("QMT 场外基金申购已提交 code=%s amount=%s order_id=%s", quote.code, amount, order_id)
        order = {
            "order_id": str(order_id),
            "broker_order_id": order_id,
            "code": quote.code,
            "name": quote.name,
            "market": "OTC_FUND",
            "instrument_type": "otc_fund",
            "currency": "CNY",
            "side": "subscribe",
            "quantity": None if estimate is None else estimate.estimated_shares,
            "price": None if estimate is None else estimate.nav,
            "amount": amount,
            "commission": None if estimate is None else estimate.fee,
            "status": "accepted",
            "estimated_shares": None if estimate is None else estimate.estimated_shares,
            "nav_is_estimate": None if estimate is None else estimate.nav_is_estimate,
            "broker": self.name,
            "live": True,
            "warnings": warnings,
            "analysis_id": analysis_id,
        }
        return order

    async def redeem(
        self,
        user_id: str,
        code: str,
        shares: float,
        *,
        confirm_live: bool = False,
    ) -> Dict[str, Any]:
        del user_id
        self._assert_live(confirm_live)
        shares = round(float(shares), 2)
        if abs(shares - round(shares)) > 1e-8 or shares < 1:
            raise OtcFundError("QMT 赎回数量按整数份额提交。小数份额请留在持仓里，或改用模拟赎回")
        quote = self._quote(code)
        order_id = self.client.redeem(quote.code, int(round(shares)))
        if not isinstance(order_id, int) or order_id <= 0:
            raise OtcFundError(f"QMT 拒绝了场外基金赎回，返回 {order_id}")
        return {
            "order_id": str(order_id),
            "broker_order_id": order_id,
            "code": quote.code,
            "name": quote.name,
            "market": "OTC_FUND",
            "instrument_type": "otc_fund",
            "side": "redeem",
            "quantity": int(round(shares)),
            "amount": None,
            "status": "accepted",
            "broker": self.name,
            "live": True,
        }

    async def list_positions(self, user_id: str) -> List[Dict[str, Any]]:
        del user_id
        return list(self.client.query_positions() or [])

    async def list_orders(self, user_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        del user_id
        orders = list(self.client.query_orders() or [])
        return orders[:limit]

    async def get_order(self, user_id: str, order_id: str) -> Dict[str, Any]:
        for order in await self.list_orders(user_id, limit=500):
            if str(order.get("order_id")) == str(order_id):
                return order
        raise OtcFundError(f"订单不存在: {order_id}")


class XtQuantOtcFundClient:
    """对已登录 MiniQMT 的薄封装。连接方式与现有 QMT 只读查询相同。"""

    def __init__(self, config: Any):
        self.config = config

    def purchase(self, code: str, amount_cny: int) -> int:
        return self._submit("subscribe", code, int(amount_cny))

    def redeem(self, code: str, shares: int) -> int:
        return self._submit("redeem", code, int(shares))

    def query_positions(self) -> List[Dict[str, Any]]:
        def _read(trader, account):
            rows = []
            suffix = str(self.config.qmt_code_suffix or ".OF").upper()
            for item in trader.query_stock_positions(account) or []:
                stock_code = str(getattr(item, "stock_code", "") or "")
                if not stock_code.upper().endswith(suffix):
                    continue
                volume = getattr(item, "volume", 0) or 0
                rows.append({
                    "code": stock_code.split(".")[0],
                    "qmt_code": stock_code,
                    "name": stock_code,
                    "market": "OTC_FUND",
                    "instrument_type": "otc_fund",
                    "currency": "CNY",
                    "quantity": float(volume),
                    "available_qty": float(getattr(item, "can_use_volume", 0) or 0),
                    "avg_cost": float(getattr(item, "open_price", 0) or 0),
                    "market_value": getattr(item, "market_value", None),
                    "broker": "qmt",
                    "live": True,
                })
            return rows

        return self._with_trader(_read)

    def query_orders(self) -> List[Dict[str, Any]]:
        def _read(trader, account):
            rows = []
            suffix = str(self.config.qmt_code_suffix or ".OF").upper()
            for item in trader.query_stock_orders(account) or []:
                stock_code = str(getattr(item, "stock_code", "") or "")
                strategy = str(getattr(item, "strategy_name", "") or "")
                if strategy != ORDER_STRATEGY and not stock_code.upper().endswith(suffix):
                    continue
                rows.append({
                    "order_id": str(getattr(item, "order_id", "")),
                    "code": stock_code.split(".")[0],
                    "qmt_code": stock_code,
                    "market": "OTC_FUND",
                    "instrument_type": "otc_fund",
                    "side": "subscribe" if int(getattr(item, "order_type", 0) or 0) == OPT_OTC_FUND_PURCHASE else "unknown",
                    "quantity": getattr(item, "order_volume", None),
                    "price": getattr(item, "price", None),
                    "status": str(getattr(item, "order_status", "accepted")),
                    "broker": "qmt",
                    "live": True,
                })
            return rows

        return self._with_trader(_read)

    def _submit(self, side: str, code: str, volume: int) -> int:
        def _send(trader, account):
            from xtquant import xtconstant  # type: ignore

            args = build_qmt_order_args(
                xtconstant,
                side,
                code,
                volume,
                self.config.qmt_code_suffix or ".OF",
            )
            return trader.order_stock(
                account,
                args["stock_code"],
                args["order_type"],
                args["order_volume"],
                args["price_type"],
                args["price"],
                args["strategy_name"],
                args["order_remark"],
            )

        result = self._with_trader(_send)
        try:
            return int(result)
        except (TypeError, ValueError) as exc:
            raise OtcFundError(f"QMT 返回了无法识别的委托号: {result}") from exc

    def _with_trader(self, action):
        account_id = str(self.config.qmt_account_id or "").strip()
        if not account_id:
            raise OtcFundError("缺少 QMT_ACCOUNT_ID。使用已在 MiniQMT 登录的资金账号，不要把密码写进配置")

        from app.services.data_sources.qmt_adapter import QMTAdapter, _get_xttrader

        xttrader = _get_xttrader()
        if xttrader is None:
            raise OtcFundError("未安装 xtquant.xttrader，无法连接 MiniQMT")

        userdata_dir = QMTAdapter()._resolve_qmt_userdata_dir()
        if not userdata_dir:
            raise OtcFundError("未找到 QMT userdata 目录。请设置 QMT_DATA_DIR 为 MiniQMT 的 userdata_mini")

        try:
            from xtquant.xttype import StockAccount  # type: ignore
        except ImportError as exc:
            raise OtcFundError("xtquant.xttype 不可用，无法构建资金账号") from exc

        trader = None
        try:
            import time

            session = int(time.time() * 1000) % 2147483647
            trader = xttrader.XtQuantTrader(userdata_dir, session)
            trader.start()
            connected = trader.connect()
            if connected != 0:
                raise OtcFundError(f"MiniQMT 连接失败，返回码 {connected}")
            account = StockAccount(account_id, self.config.qmt_account_type or "STOCK")
            subscribed = trader.subscribe(account)
            if subscribed not in (0, None):
                logger.info("QMT 账号订阅返回 %s", subscribed)
            return action(trader, account)
        finally:
            if trader is not None:
                try:
                    trader.stop()
                except Exception:
                    logger.debug("关闭 QMT 交易连接失败", exc_info=True)
