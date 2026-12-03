"""场外基金申购：金额估算、T+1 确认、模拟账本和 QMT 实盘开关。"""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.services.otc_fund.calendar import subscription_dates
from app.services.otc_fund.codes import normalize_otc_fund_code
from app.services.otc_fund.config import OtcFundConfig
from app.services.otc_fund.dry_run import run_dry_run
from app.services.otc_fund.errors import LiveTradingDisabled, OtcFundError
from app.services.otc_fund.ledger import InMemoryFundLedger, MongoPaperFundLedger
from app.services.otc_fund.models import FundQuote
from app.services.otc_fund.paper_broker import PaperOtcFundBroker
from app.services.otc_fund.pricing import estimate_subscription
from app.services.otc_fund.qmt_broker import (
    LIVE_CONFIRM_PHRASE,
    ORDER_STRATEGY,
    QmtOtcFundBroker,
    build_qmt_order_args,
    require_otc_order_type,
)
from app.services.otc_fund.profile import render_otc_fund_profile
from app.services.otc_fund.research import PayloadResearchProvider, normalize_fund_payload

FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "otc_fund" / "000001.json"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _clock(moment: datetime):
    def provider():
        return moment
    return provider


def _quote(**overrides) -> FundQuote:
    payload = dict(
        code="000001",
        name="华夏成长混合",
        fund_type="混合型",
        nav=1.052,
        nav_date="2026-12-02",
        accumulated_nav=3.456,
        purchase_status="open",
        purchase_status_raw="开放申购|开放赎回",
        redeem_status="open",
        min_purchase_amount=1.0,
        fee_rate=0.015,
        redeem_fee_rate=None,
        source="test",
    )
    payload.update(overrides)
    return FundQuote(**payload)


def _paper(quote: FundQuote, moment: datetime, cash: float = 1_000_000) -> PaperOtcFundBroker:
    return PaperOtcFundBroker(
        ledger=InMemoryFundLedger(initial_cash=cash),
        research=type("Provider", (), {"get_quote": lambda self, code: quote})(),
        now_provider=_clock(moment),
    )


class _Xt:
    OPT_OTC_FUND_PURCHASE = 201
    OPT_OTC_FUND_REDEMPTION = 202
    LATEST_PRICE = 5
    STOCK_BUY = 23


class _FakeQmt:
    def __init__(self):
        self.purchase_calls = []
        self.redeem_calls = []
        self.orders = []
        self.positions = []

    def purchase(self, code, amount):
        self.purchase_calls.append((code, amount))
        order = {"order_id": 88, "code": code, "status": "accepted", "live": True}
        self.orders.append(order)
        return 88

    def redeem(self, code, shares):
        self.redeem_calls.append((code, shares))
        return 89

    def query_orders(self):
        return self.orders

    def query_positions(self):
        return self.positions


def _live_config(**overrides) -> OtcFundConfig:
    config = OtcFundConfig(
        broker="qmt",
        live_trading=True,
        live_confirm=LIVE_CONFIRM_PHRASE,
        qmt_account_id="100000",
    )
    for key, value in overrides.items():
        setattr(config, key, value)
    return config


def test_subscription_dates_follow_cutoff_and_weekends():
    wednesday_morning = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    assert subscription_dates(wednesday_morning) == ("2026-12-02", "2026-12-03")

    wednesday_close = datetime(2026, 12, 2, 15, 0, tzinfo=SHANGHAI)
    assert subscription_dates(wednesday_close) == ("2026-12-03", "2026-12-04")

    friday_after_close = datetime(2026, 12, 4, 16, 0, tzinfo=SHANGHAI)
    assert subscription_dates(friday_after_close) == ("2026-12-07", "2026-12-08")

    saturday = datetime(2026, 12, 5, 11, 0, tzinfo=SHANGHAI)
    assert subscription_dates(saturday) == ("2026-12-07", "2026-12-08")


def test_inner_fee_and_share_truncation():
    estimate = estimate_subscription(
        _quote(),
        1000,
        now=datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI),
    )
    assert estimate.fee == 14.78
    assert estimate.net_amount == 985.22
    assert estimate.estimated_shares == 936.52
    assert estimate.fee_rate_source == "quote"
    assert estimate.nav_is_estimate is False


def test_missing_fee_uses_generic_schedule():
    estimate = estimate_subscription(
        _quote(fee_rate=None),
        1000,
        now=datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI),
    )
    assert estimate.fee_rate == 0.015
    assert estimate.fee_rate_source == "generic_fallback"
    assert any("通用股票型" in item for item in estimate.warnings)


def test_fund_code_rejects_exchange_symbols_and_accepts_otc_code():
    assert normalize_otc_fund_code("000001") == "000001"
    assert normalize_otc_fund_code("000001.OF") == "000001"
    with pytest.raises(OtcFundError):
        normalize_otc_fund_code("510050")
    with pytest.raises(OtcFundError):
        normalize_otc_fund_code("159919")
    with pytest.raises(OtcFundError):
        normalize_otc_fund_code("600519.SH")


def test_recorded_payload_prefers_nav_series():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    quote = normalize_fund_payload("000001", payload, source="fixture")
    assert quote.name == "华夏成长混合"
    assert quote.nav == 1.052
    assert quote.nav_date == "2026-12-02"
    assert quote.fee_rate == 0.015
    assert quote.purchase_status == "open"
    assert quote.min_purchase_amount == 1.0
    assert quote.accumulated_nav == 3.456


def test_dry_run_does_not_place_an_order():
    result = run_dry_run([
        "--code", "000001",
        "--amount", "1000",
        "--fixture", str(FIXTURE),
        "--now", "2026-12-02T10:00:00+08:00",
    ])
    assert result["order_placed"] is False
    assert result["estimate"]["estimated_shares"] == 936.52
    assert result["execution"]["broker"] == "paper"
    assert result["execution"]["live_trading"] is False


@pytest.mark.asyncio
async def test_service_research_method_is_not_shadowed_by_provider():
    from app.services.otc_fund.config import OtcFundConfig
    from app.services.otc_fund.service import OtcFundService

    provider = PayloadResearchProvider({"000001": json.loads(FIXTURE.read_text(encoding="utf-8"))})
    service = OtcFundService(
        broker=None,
        research=provider,
        config=OtcFundConfig(),
        now_provider=_clock(datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)),
    )
    result = await service.research("000001", 1000)
    assert result["order_placed"] is False
    assert result["estimate"]["estimated_shares"] == 936.52
    assert result["execution"]["broker"] == "paper"
    assert result["execution"]["live_trading"] is False


@pytest.mark.asyncio
async def test_research_for_the_page_includes_analysis_and_redeem_estimate_without_ordering():
    """网页查询要同时给出研究和申购/赎回估算，并且不能改模拟账户。"""
    moment = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    broker = _paper(_quote(), moment, cash=1_000_000)
    from app.services.otc_fund.service import OtcFundService

    service = OtcFundService(
        broker=broker,
        research=broker.research,
        config=OtcFundConfig(),
        now_provider=_clock(moment),
    )
    result = await service.research("000001", amount=1000, shares=100)

    assert result["order_placed"] is False
    assert result["estimate"]["fee"] == 14.78
    assert result["estimate"]["estimated_shares"] == 936.52
    assert result["estimate"]["application_date"] == "2026-12-02"
    assert result["estimate"]["confirm_date"] == "2026-12-03"
    assert "华夏成长混合" in result["report"]
    assert "1.052" in result["report"]
    assert "936.52" in result["report"]
    assert "2026-12-02" in result["report"]
    assert "2026-12-03" in result["report"]
    assert "不会提交" in result["report"]

    redeem = result["redeem_estimate"]
    assert redeem["shares"] == 100
    assert redeem["nav"] == 1.052
    assert redeem["fee"] == 0
    assert redeem["gross_amount"] == 105.2
    assert redeem["net_amount"] == 105.2
    assert redeem["application_date"] == "2026-12-02"
    assert redeem["confirm_date"] == "2026-12-03"
    assert any("赎回费" in item for item in redeem["warnings"])

    balances = await broker.ledger.get_balances("user-1")
    assert balances["cash"] == 1_000_000
    assert broker.ledger.orders == []


def test_research_tool_estimates_without_ordering():
    provider = PayloadResearchProvider({"000001": json.loads(FIXTURE.read_text(encoding="utf-8"))})
    text = render_otc_fund_profile(
        "000001",
        1000,
        provider=provider,
        now=datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI),
    )
    assert "华夏成长混合" in text
    assert "936.52" in text
    assert "不会提交申购" in text


@pytest.mark.asyncio
async def test_paper_subscribe_holds_shares_until_confirm_date():
    moment = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    broker = _paper(_quote(), moment)
    order = await broker.subscribe("user-1", "000001", 1000)

    assert order["status"] == "pending_confirm"
    assert order["live"] is False
    assert order["confirm_date"] == "2026-12-03"
    assert order["estimated_shares"] == 936.52
    balances = await broker.ledger.get_balances("user-1")
    assert balances["cash"] == 999_000
    positions = await broker.list_positions("user-1")
    assert positions[0]["quantity"] == 936.52
    assert positions[0]["available_qty"] == 0
    assert positions[0]["market"] == "OTC_FUND"

    broker.now_provider = _clock(datetime(2026, 12, 3, 9, 0, tzinfo=SHANGHAI))
    positions = await broker.list_positions("user-1")
    assert positions[0]["available_qty"] == 936.52
    confirmed = await broker.get_order("user-1", order["order_id"])
    assert confirmed["status"] == "confirmed"
    assert len(broker.ledger.trades) == 1


@pytest.mark.asyncio
async def test_second_subscription_updates_average_cost_and_cash():
    moment = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    broker = _paper(_quote(), moment)
    await broker.subscribe("user-1", "000001", 1000)
    await broker.subscribe("user-1", "000001", 1000)
    position = (await broker.ledger.list_positions("user-1"))[0]
    assert position["quantity"] == 1873.04
    assert position["avg_cost"] == round(2000 / 1873.04, 6)
    balances = await broker.ledger.get_balances("user-1")
    assert balances["cash"] == 998_000


@pytest.mark.asyncio
async def test_paper_rejects_paused_fund_low_amount_and_insufficient_cash():
    moment = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    paused = _paper(_quote(purchase_status="paused", purchase_status_raw="暂停申购"), moment)
    with pytest.raises(OtcFundError, match="不可申购"):
        await paused.subscribe("user-1", "000001", 1000)
    assert (await paused.ledger.get_balances("user-1"))["cash"] == 1_000_000

    small = _paper(_quote(min_purchase_amount=100), moment)
    with pytest.raises(OtcFundError, match="起购金额"):
        await small.subscribe("user-1", "000001", 10)

    poor = _paper(_quote(), moment, cash=50)
    with pytest.raises(OtcFundError, match="可用CNY不足"):
        await poor.subscribe("user-1", "000001", 1000)


@pytest.mark.asyncio
async def test_redeem_waits_for_confirmation_and_credits_cash_later():
    moment = datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)
    broker = _paper(_quote(), moment)
    await broker.subscribe("user-1", "000001", 1000)
    with pytest.raises(OtcFundError, match="可赎回份额不足"):
        await broker.redeem("user-1", "000001", 100)

    broker.now_provider = _clock(datetime(2026, 12, 3, 10, 0, tzinfo=SHANGHAI))
    redemption = await broker.redeem("user-1", "000001", 100)
    assert redemption["status"] == "pending_confirm"
    assert redemption["net_amount"] == 105.2
    position = (await broker.ledger.list_positions("user-1"))[0]
    assert position["available_qty"] == 836.52
    assert (await broker.ledger.get_balances("user-1"))["cash"] == 999_000

    broker.now_provider = _clock(datetime(2026, 12, 4, 10, 0, tzinfo=SHANGHAI))
    await broker.list_orders("user-1")
    position = (await broker.ledger.list_positions("user-1"))[0]
    assert position["quantity"] == 836.52
    assert (await broker.ledger.get_balances("user-1"))["cash"] == 999105.2


@pytest.mark.asyncio
async def test_mongo_ledger_keeps_fund_position_separate():
    ledger = MongoPaperFundLedger(_FakeDB(), initial_cash=1_000_000)
    broker = PaperOtcFundBroker(
        ledger=ledger,
        research=type("Provider", (), {"get_quote": lambda self, code: _quote()})(),
        now_provider=_clock(datetime(2026, 12, 2, 10, 0, tzinfo=SHANGHAI)),
    )
    await broker.subscribe("user-1", "000001.OF", 1000)
    stored = await ledger.get_position("user-1", "000001")
    assert stored["instrument_type"] == "otc_fund"
    assert stored["code"] == "000001"
    account = await ledger.db["paper_accounts"].find_one({"user_id": "user-1"})
    assert account["cash"]["CNY"] == 999_000
    stock_rows = [
        doc for doc in ledger.db["paper_positions"].docs
        if doc.get("instrument_type") != "otc_fund"
    ]
    assert stock_rows == []


def test_qmt_order_uses_otc_purchase_type_and_amount():
    args = build_qmt_order_args(_Xt, "subscribe", "000001", 1000, ".OF")
    assert args["stock_code"] == "000001.OF"
    assert args["order_type"] == 201
    assert args["order_type"] != _Xt.STOCK_BUY
    assert args["order_volume"] == 1000
    assert args["strategy_name"] == ORDER_STRATEGY

    class Missing:
        STOCK_BUY = 23

    class Mislabeled:
        OPT_OTC_FUND_PURCHASE = 23

    with pytest.raises(OtcFundError, match="不会改用股票买入"):
        require_otc_order_type(Missing(), "subscribe")
    with pytest.raises(OtcFundError, match="不会改用股票买入"):
        require_otc_order_type(Mislabeled(), "subscribe")


@pytest.mark.asyncio
async def test_live_purchase_requires_every_opt_in_switch():
    client = _FakeQmt()
    research = type("Provider", (), {"get_quote": lambda self, code: _quote()})()
    blocked = QmtOtcFundBroker(client, research, OtcFundConfig(broker="qmt", live_trading=False))
    with pytest.raises(LiveTradingDisabled):
        await blocked.subscribe("user-1", "000001", 1000, confirm_live=True)
    assert client.purchase_calls == []

    unconfirmed = QmtOtcFundBroker(client, research, _live_config())
    with pytest.raises(LiveTradingDisabled, match="confirm_live"):
        await unconfirmed.subscribe("user-1", "000001", 1000, confirm_live=False)
    assert client.purchase_calls == []

    with pytest.raises(OtcFundError, match="整数元"):
        await unconfirmed.subscribe("user-1", "000001", 1000.5, confirm_live=True)
    assert client.purchase_calls == []

    order = await unconfirmed.subscribe("user-1", "000001", 1000, confirm_live=True)
    assert client.purchase_calls == [("000001", 1000)]
    assert order["live"] is True
    assert order["status"] == "accepted"
    assert order["order_id"] == "88"
    orders = await unconfirmed.list_orders("user-1")
    assert orders[0]["order_id"] == 88


@pytest.mark.asyncio
async def test_live_purchase_does_not_submit_when_fund_is_paused():
    client = _FakeQmt()
    research = type("Provider", (), {"get_quote": lambda self, code: _quote(purchase_status="paused")})()
    broker = QmtOtcFundBroker(client, research, _live_config())
    with pytest.raises(OtcFundError, match="不可申购"):
        await broker.subscribe("user-1", "000001", 1000, confirm_live=True)
    assert client.purchase_calls == []


def test_live_qmt_actions_are_limited_to_admins():
    from app.services.otc_fund.config import live_fund_access_allowed

    assert live_fund_access_allowed("paper", False) is True
    assert live_fund_access_allowed("qmt", False) is False
    assert live_fund_access_allowed("qmt", True) is True


@pytest.mark.asyncio
async def test_fund_lookup_route_returns_analysis_without_placing_an_order(monkeypatch):
    """网页用的查询接口把金额和份额传给研究，不能改走申购或赎回。"""
    calls = {"subscribe": 0, "redeem": 0}

    class _Service:
        async def research(self, code, amount=None, shares=None):
            assert code == "000001"
            assert amount == 1000
            assert shares == 100
            return {
                "quote": {"code": code, "name": "华夏成长混合", "nav": 1.052},
                "estimate": {
                    "fee": 14.78,
                    "estimated_shares": 936.52,
                    "application_date": "2026-12-02",
                    "confirm_date": "2026-12-03",
                    "warnings": ["份额按最近公布的单位净值估算。"],
                },
                "redeem_estimate": {
                    "shares": shares,
                    "net_amount": 105.2,
                    "warnings": ["行情没有给出赎回费率"],
                },
                "report": "000001 场外基金研究\n不会提交申购或赎回。",
                "order_placed": False,
            }

        async def subscribe(self, *args, **kwargs):
            del args, kwargs
            calls["subscribe"] += 1

        async def redeem(self, *args, **kwargs):
            del args, kwargs
            calls["redeem"] += 1

    monkeypatch.setattr("app.routers.paper._build_otc_fund_service", lambda: _Service())
    from app.routers.paper import get_otc_fund_quote

    result = await get_otc_fund_quote(
        "000001",
        amount=1000,
        shares=100,
        current_user={"id": "user-1"},
    )
    assert result["success"] is True
    assert result["data"]["order_placed"] is False
    assert result["data"]["estimate"]["estimated_shares"] == 936.52
    assert result["data"]["estimate"]["application_date"] == "2026-12-02"
    assert result["data"]["redeem_estimate"]["net_amount"] == 105.2
    assert "不会提交" in result["data"]["report"]
    assert calls == {"subscribe": 0, "redeem": 0}


def test_stock_position_query_excludes_otc_funds():
    from app.routers.paper import _is_otc_fund_position, _position_quantity, _stock_position_filter

    query = _stock_position_filter("user-1", "000001")
    assert query["instrument_type"] == {"$ne": "otc_fund"}
    fund = {"instrument_type": "otc_fund", "quantity": 936.52}
    stock = {"quantity": 100}
    assert _is_otc_fund_position(fund) is True
    assert _position_quantity(fund) == 936.52
    assert _position_quantity(stock) == 100


class _FakeCursor:
    def __init__(self, docs):
        self.docs = list(docs)

    def sort(self, key, direction):
        self.docs.sort(key=lambda item: item.get(key) or "", reverse=direction < 0)
        return self

    def limit(self, count):
        self.docs = self.docs[:count]
        return self

    async def to_list(self, length=None):
        del length
        return list(self.docs)


class _FakeCollection:
    def __init__(self):
        self.docs = []

    def _match(self, doc, query):
        return all(doc.get(key) == value for key, value in query.items())

    async def find_one(self, query):
        for doc in self.docs:
            if self._match(doc, query):
                return doc
        return None

    async def insert_one(self, doc):
        self.docs.append(doc)

    async def delete_one(self, query):
        self.docs = [doc for doc in self.docs if not self._match(doc, query)]

    async def update_one(self, query, update):
        doc = await self.find_one(query)
        if doc is None:
            return
        for path, value in (update.get("$set") or {}).items():
            _assign(doc, path, value)
        for path, value in (update.get("$inc") or {}).items():
            _assign(doc, path, _read(doc, path, 0) + value)

    def find(self, query):
        return _FakeCursor([doc for doc in self.docs if self._match(doc, query)])


class _FakeDB(dict):
    def __getitem__(self, name):
        if name not in self:
            super().__setitem__(name, _FakeCollection())
        return super().__getitem__(name)


def _assign(doc, path, value):
    cursor = doc
    parts = path.split(".")
    for part in parts[:-1]:
        cursor = cursor.setdefault(part, {})
    cursor[parts[-1]] = value


def _read(doc, path, default=None):
    cursor = doc
    for part in path.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return default
        cursor = cursor[part]
    return cursor
