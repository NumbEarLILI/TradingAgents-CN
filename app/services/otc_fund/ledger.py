"""模拟账户账本。

场外基金写进现有的 paper_accounts / paper_positions / paper_orders / paper_trades。
持仓用 instrument_type=otc_fund 与同代码股票分开，避免 000001 这样的重叠代码串仓。
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from app.services.otc_fund.errors import OtcFundError

# 与 app.routers.paper.INITIAL_CASH_BY_MARKET["CNY"] 一致。
DEFAULT_PAPER_CNY = 1_000_000.0
OTC_INSTRUMENT = "otc_fund"


def _now_iso() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()


class InMemoryFundLedger:
    """单元测试使用的账本，字段与 Mongo 账本一致。"""

    def __init__(self, initial_cash: float = DEFAULT_PAPER_CNY):
        self.initial_cash = float(initial_cash)
        self.accounts: Dict[str, Dict[str, float]] = {}
        self.positions: Dict[tuple, Dict[str, Any]] = {}
        self.orders: List[Dict[str, Any]] = []
        self.trades: List[Dict[str, Any]] = []

    async def ensure_account(self, user_id: str) -> None:
        self.accounts.setdefault(user_id, {"cash": self.initial_cash, "realized_pnl": 0.0})

    async def get_balances(self, user_id: str) -> Dict[str, float]:
        await self.ensure_account(user_id)
        account = self.accounts[user_id]
        return {"cash": float(account["cash"]), "realized_pnl": float(account["realized_pnl"])}

    async def add_cash(self, user_id: str, delta: float, realized_delta: float = 0.0) -> None:
        await self.ensure_account(user_id)
        account = self.accounts[user_id]
        account["cash"] = round(float(account["cash"]) + float(delta), 2)
        account["realized_pnl"] = round(float(account["realized_pnl"]) + float(realized_delta), 2)

    async def get_position(self, user_id: str, code: str) -> Optional[Dict[str, Any]]:
        position = self.positions.get((user_id, code))
        return dict(position) if position else None

    async def save_position(self, position: Dict[str, Any]) -> None:
        self.positions[(position["user_id"], position["code"])] = dict(position)

    async def delete_position(self, user_id: str, code: str) -> None:
        self.positions.pop((user_id, code), None)

    async def list_positions(self, user_id: str) -> List[Dict[str, Any]]:
        return [dict(item) for (uid, _), item in self.positions.items() if uid == user_id]

    async def insert_order(self, order: Dict[str, Any]) -> None:
        self.orders.append(dict(order))

    async def list_orders(
        self,
        user_id: str,
        limit: Optional[int] = 50,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        rows = [dict(item) for item in self.orders if item.get("user_id") == user_id]
        if status:
            rows = [item for item in rows if item.get("status") == status]
        rows.sort(key=lambda item: item.get("created_at") or "", reverse=True)
        if limit is None:
            return rows
        return rows[:limit]

    async def get_order(self, user_id: str, order_id: str) -> Optional[Dict[str, Any]]:
        for item in self.orders:
            if item.get("user_id") == user_id and item.get("order_id") == order_id:
                return dict(item)
        return None

    async def update_order(self, user_id: str, order_id: str, fields: Dict[str, Any]) -> None:
        for item in self.orders:
            if item.get("user_id") == user_id and item.get("order_id") == order_id:
                item.update(fields)
                return
        raise OtcFundError(f"订单不存在: {order_id}")

    async def insert_trade(self, trade: Dict[str, Any]) -> None:
        self.trades.append(dict(trade))


def _cash_cny(account: Dict[str, Any]) -> float:
    cash = account.get("cash", 0)
    if isinstance(cash, dict):
        return float(cash.get("CNY") or 0)
    return float(cash or 0)


def _pnl_cny(account: Dict[str, Any]) -> float:
    pnl = account.get("realized_pnl", 0)
    if isinstance(pnl, dict):
        return float(pnl.get("CNY") or 0)
    return float(pnl or 0)


class MongoPaperFundLedger:
    """把场外基金流水写进模拟交易集合。"""

    def __init__(self, db: Any, initial_cash: float = DEFAULT_PAPER_CNY):
        self.db = db
        self.initial_cash = float(initial_cash)

    async def ensure_account(self, user_id: str) -> None:
        account = await self.db["paper_accounts"].find_one({"user_id": user_id})
        now = _now_iso()
        if not account:
            await self.db["paper_accounts"].insert_one({
                "user_id": user_id,
                "cash": {"CNY": self.initial_cash, "HKD": 0.0, "USD": 0.0},
                "realized_pnl": {"CNY": 0.0, "HKD": 0.0, "USD": 0.0},
                "created_at": now,
                "updated_at": now,
            })
            return

        updates: Dict[str, Any] = {}
        if not isinstance(account.get("cash"), dict):
            updates["cash"] = {"CNY": float(account.get("cash") or 0), "HKD": 0.0, "USD": 0.0}
        if not isinstance(account.get("realized_pnl"), dict):
            updates["realized_pnl"] = {"CNY": float(account.get("realized_pnl") or 0), "HKD": 0.0, "USD": 0.0}
        if updates:
            updates["updated_at"] = now
            await self.db["paper_accounts"].update_one({"user_id": user_id}, {"$set": updates})

    async def get_balances(self, user_id: str) -> Dict[str, float]:
        await self.ensure_account(user_id)
        account = await self.db["paper_accounts"].find_one({"user_id": user_id})
        return {"cash": _cash_cny(account or {}), "realized_pnl": _pnl_cny(account or {})}

    async def add_cash(self, user_id: str, delta: float, realized_delta: float = 0.0) -> None:
        await self.ensure_account(user_id)
        await self.db["paper_accounts"].update_one(
            {"user_id": user_id},
            {
                "$inc": {"cash.CNY": float(delta), "realized_pnl.CNY": float(realized_delta)},
                "$set": {"updated_at": _now_iso()},
            },
        )

    def _position_query(self, user_id: str, code: Optional[str] = None) -> Dict[str, Any]:
        query: Dict[str, Any] = {"user_id": user_id, "instrument_type": OTC_INSTRUMENT}
        if code is not None:
            query["code"] = code
        return query

    async def get_position(self, user_id: str, code: str) -> Optional[Dict[str, Any]]:
        return await self.db["paper_positions"].find_one(self._position_query(user_id, code))

    async def save_position(self, position: Dict[str, Any]) -> None:
        payload = {key: value for key, value in position.items() if key != "_id"}
        payload["instrument_type"] = OTC_INSTRUMENT
        existing = await self.get_position(position["user_id"], position["code"])
        if existing:
            await self.db["paper_positions"].update_one(
                self._position_query(position["user_id"], position["code"]),
                {"$set": payload},
            )
            return
        await self.db["paper_positions"].insert_one(payload)

    async def delete_position(self, user_id: str, code: str) -> None:
        await self.db["paper_positions"].delete_one(self._position_query(user_id, code))

    async def list_positions(self, user_id: str) -> List[Dict[str, Any]]:
        cursor = self.db["paper_positions"].find(self._position_query(user_id))
        return await cursor.to_list(None)

    async def insert_order(self, order: Dict[str, Any]) -> None:
        payload = dict(order)
        payload["instrument_type"] = OTC_INSTRUMENT
        await self.db["paper_orders"].insert_one(payload)

    async def list_orders(
        self,
        user_id: str,
        limit: Optional[int] = 50,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        query: Dict[str, Any] = {"user_id": user_id, "instrument_type": OTC_INSTRUMENT}
        if status:
            query["status"] = status
        cursor = self.db["paper_orders"].find(query).sort("created_at", -1)
        if limit is not None:
            cursor = cursor.limit(limit)
        return await cursor.to_list(None)

    async def get_order(self, user_id: str, order_id: str) -> Optional[Dict[str, Any]]:
        return await self.db["paper_orders"].find_one({
            "user_id": user_id,
            "order_id": order_id,
            "instrument_type": OTC_INSTRUMENT,
        })

    async def update_order(self, user_id: str, order_id: str, fields: Dict[str, Any]) -> None:
        await self.db["paper_orders"].update_one(
            {"user_id": user_id, "order_id": order_id, "instrument_type": OTC_INSTRUMENT},
            {"$set": fields},
        )

    async def insert_trade(self, trade: Dict[str, Any]) -> None:
        payload = dict(trade)
        payload["instrument_type"] = OTC_INSTRUMENT
        await self.db["paper_trades"].insert_one(payload)
